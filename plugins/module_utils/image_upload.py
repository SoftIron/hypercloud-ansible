# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Resumable local file upload to datastore staging, followed by v2 image registration."""
import base64
import os
import re
import stat
import time

from ansible_collections.hypercloud.ansible.plugins.module_utils.day2 import ResourceReader, usable_id
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.image_states import BUSY, image_state
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import resource_records, scoped
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import normalize, render
from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import Deadline


UPLOAD_PATH = '/v3-preview/upload'
TUS = {'Tus-Resumable': '1.0.0'}
MIB = 1024 * 1024
MAX_STALLED_ATTEMPTS = 4


def header_int(headers, name):
    value = headers.get(name)
    if value is None or not re.fullmatch(r'[0-9]+', value.strip()):
        raise ManifoldError('Upload service response has no usable ' + name)
    return int(value)


class ImageUploadOperation(ResourceReader):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        # The transfer is bounded per request; wait_timeout starts once the image is registered.
        self.deadline = None
        self.upload_id = params.get('upload_id')
        self.sent = 0
        if not params['name'].strip():
            raise ManifoldError('name must not be empty')
        if self.upload_id is not None and not re.fullmatch(r'[0-9A-Za-z_-]+', self.upload_id):
            raise ManifoldError('upload_id is not a valid upload identifier')
        if not 1 <= params.get('chunk_size', 32) <= 1024:
            raise ManifoldError('chunk_size must be between 1 and 1024 MiB')
        self.fields = normalize(params.get('attributes') or {})
        if set(self.fields) & {'NAME', 'TYPE', 'PATH', 'SIZE'}:
            raise ManifoldError('Use name, image_type, and src rather than NAME, TYPE, PATH, or SIZE attributes')

    def result(self, completed=False):
        result = super().result(completed)
        image = self.observation if isinstance(self.observation, dict) else {}
        result.update(upload_id=self.upload_id, bytes_uploaded=self.sent, image_state=image.get('state'))
        return result

    def staging_dir(self):
        directory = self.p.get('staging_dir')
        if directory is None:
            template = self.read_resource('datastore', self.p['datastore_id']).get('template')
            directory = template.get('staging_dir') if isinstance(template, dict) else None
        if not isinstance(directory, str) or not directory.startswith('/'):
            raise ManifoldError('Datastore does not expose an absolute staging directory; supply staging_dir')
        return directory.rstrip('/')

    def allocate(self, name, size):
        headers = dict(TUS, **{'Upload-Length': str(size),
                               'Upload-Metadata': 'filename ' + base64.b64encode(name.encode('utf-8')).decode('ascii')})
        response = self.client.exchange(UPLOAD_PATH, 'POST', headers)
        # Only the final segment is used, so a response cannot redirect the transfer to another host.
        identifier = (response.get('Location') or '').rstrip('/').rpartition('/')[2]
        if not re.fullmatch(r'[0-9A-Za-z_-]+', identifier):
            raise ManifoldError('Upload service response has no usable upload identifier')
        self.upload_id = identifier

    def offset(self, size):
        headers = self.client.exchange(UPLOAD_PATH + '/' + self.upload_id, 'HEAD', dict(TUS))
        if header_int(headers, 'Upload-Length') != size:
            raise ManifoldError('Upload was created for a file of a different size')
        offset = header_int(headers, 'Upload-Offset')
        if offset > size:
            raise ManifoldError('Upload service reported an offset beyond the end of the file')
        return offset

    def transfer(self, source, size, offset):
        """Send chunks; the server rejects any chunk that does not start at its current offset."""
        failures, confirmed = 0, offset
        while offset is None or offset < size:
            try:
                if offset is None:
                    offset = self.offset(size)
                    if offset > confirmed:
                        self.sent += offset - confirmed
                        confirmed, failures = offset, 0
                    continue
                source.seek(offset)
                chunk = source.read(min(self.p.get('chunk_size', 32) * MIB, size - offset))
                if not chunk:
                    raise ManifoldError('src became shorter during the upload')
                headers = dict(TUS, **{'Upload-Offset': str(offset), 'Content-Type': 'application/offset+octet-stream'})
                reached = header_int(self.client.exchange(UPLOAD_PATH + '/' + self.upload_id, 'PATCH', headers, chunk), 'Upload-Offset')
                if not offset < reached <= offset + len(chunk):
                    raise ManifoldError('Upload service reported an unexpected offset')
                self.sent += reached - offset
                offset = confirmed = reached
                failures = 0
            except ManifoldError as exc:
                # Dropped connections, server errors, offset conflicts, and stale upload locks are resumable.
                failures += 1
                if exc.status is None or not (exc.status in (-1, 409, 423) or exc.status >= 500) or failures >= MAX_STALLED_ATTEMPTS:
                    raise
                time.sleep(self.p.get('poll_interval', 2))
                offset = None

    def upload(self, source, before):
        self.attempted, self.pending = True, 'upload'
        resuming = self.upload_id is not None
        if not resuming:
            self.allocate(os.path.basename(self.p['src']), before.st_size)
        try:
            offset = self.offset(before.st_size) if resuming else 0
            self.submitted = True
            self.actions.append('upload')
            self.transfer(source, before.st_size, offset)
            after = os.stat(self.p['src'])
            if (after.st_size, after.st_mtime_ns, after.st_ino) != (before.st_size, before.st_mtime_ns, before.st_ino):
                raise ManifoldError('src changed during the upload; start a new upload')
        except ManifoldError as exc:
            raise ManifoldError('{} Upload ID: {}.'.format(exc, self.upload_id), status=exc.status) from exc
        self.pending = None

    def execute(self):
        p = self.p
        existing = scoped(resource_records(self.client, 'image'), p['name'])
        if len(existing) > 1:
            raise ManifoldError('Image name is ambiguous; choose a unique name')
        if existing:
            self.identifier = usable_id(existing[0].get('id'), 'Existing image')
            self.observation = existing[0]
            return self.result(completed=True)
        directory = self.staging_dir()
        try:
            with open(p['src'], 'rb') as source:
                before = os.fstat(source.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size == 0:
                    raise ManifoldError('src must be a nonempty regular file')
                if self.check:
                    self.actions.append('upload')
                else:
                    self.upload(source, before)
        except OSError as exc:
            raise ManifoldError('Cannot read src: ' + (exc.strerror or 'I/O error'))
        fields = dict(self.fields, NAME=p['name'], TYPE=p.get('image_type') or 'OS', PATH='{}/{}'.format(directory, self.upload_id))
        response = self.write('create', '/v2/cloud/image', dict(
            template=render(fields), datastore=p['datastore_id'], enforce_capacity=p.get('enforce_capacity', True)), method='POST')
        if self.check:
            return self.result()
        identifier = response.get('image') if isinstance(response, dict) else None
        if not isinstance(identifier, int) or isinstance(identifier, bool) or identifier < 0:
            raise ManifoldError('Image creation accepted without a usable image ID; inspect images by name before retrying')
        self.identifier = identifier
        if not p.get('wait', True):
            return self.result()
        self.deadline = Deadline(p.get('wait_timeout', 300), p.get('poll_interval', 2))

        def read():
            try:
                return self.read_resource('image', identifier)
            except ManifoldError as exc:
                if exc.status == 404:
                    return None
                raise

        def imported(image):
            if image is None:
                return False
            if p.get('expected_state') is not None:
                return str(image.get('state')) == str(p['expected_state'])
            state = image_state(image)
            if state == 'error':
                raise ManifoldError('Image import failed; the new image is in the error state')
            return state not in BUSY
        self.poll(read, imported)
        if self.observation.get('name') != p['name']:
            raise ManifoldError('Creation response refers to an unexpected image name')
        return self.result(completed=True)
