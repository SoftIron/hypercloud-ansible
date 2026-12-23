"""Resumable upload, registration, and refusal contracts."""
import io
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.image_upload import MIB, UPLOAD_PATH, ImageUploadOperation


class Server:
    """Minimal upload and image service with scripted failures."""

    def __init__(self):
        self.images, self.calls, self.data, self.size = [], [], b'', None
        self.failures = []
        self.location = '/manifold-api/v3-preview/upload/abc123'
        self.staging = '/staging/tmp/'
        self.image_error = None
        self.states = [1]

    def remember_secret(self, value):
        pass

    def exchange(self, path, method, headers, data=None, deadline=None):
        self.calls.append((method, path, len(data or b'')))
        if method == 'POST':
            self.size = int(headers['Upload-Length'])
            return {'Location': self.location}
        if method == 'HEAD':
            return {'Upload-Offset': str(len(self.data)), 'Upload-Length': str(self.size)}
        assert int(headers['Upload-Offset']) == len(self.data)
        if self.failures:
            status, kept = self.failures.pop(0)
            self.data += data[:kept]
            raise ManifoldError('interrupted', status=status)
        self.data += data
        return {'Upload-Offset': str(len(self.data))}

    def request(self, path, method='GET', body=None, deadline=None):
        if method == 'POST':
            self.calls.append((method, path, body))
            if self.image_error:
                raise self.image_error
            self.images.append(dict(id=0, name='disk', state=self.states[0]))
            return {'image': 0}
        if path == '/v2/cloud/image':
            return {'images': self.images or None}
        if path.startswith('/v2/cloud/datastore/'):
            return {'datastore': dict(id=1, template={'staging_dir': self.staging})}
        self.images[0]['state'] = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {'image': self.images[0]}


class ImageUploadTests(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.content = os.urandom(2 * MIB + 5)
        handle, self.src = tempfile.mkstemp()
        self.addCleanup(os.unlink, self.src)
        with os.fdopen(handle, 'wb') as stream:
            stream.write(self.content)
        sleeper = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.image_upload.time.sleep')
        self.sleep = sleeper.start()
        self.addCleanup(sleeper.stop)

    def upload(self, check_mode=False, **params):
        options = dict(src=self.src, name='disk', datastore_id=1, chunk_size=1, wait=True, wait_timeout=4, poll_interval=1)
        options.update(params)
        return ImageUploadOperation(self.server, options, check_mode).run()

    def test_chunks_registration_and_repeat(self):
        result = self.upload()
        self.assertEqual(self.server.data, self.content)
        self.assertEqual((result['resource_id'], result['actions'], result['completed']), (0, ['upload', 'create'], True))
        self.assertEqual((result['upload_id'], result['bytes_uploaded'], result['image_state']), ('abc123', len(self.content), 1))
        self.assertEqual([size for method, path, size in self.server.calls if method == 'PATCH'], [MIB, MIB, 5])
        self.assertEqual(self.server.calls[-1], ('POST', '/v2/cloud/image', dict(
            datastore=1, enforce_capacity=True, template='NAME = "disk"\nPATH = "/staging/tmp/abc123"\nTYPE = "OS"')))
        self.server.calls.clear()
        self.assertFalse(self.upload()['changed'])
        self.assertEqual(self.server.calls, [])

    def test_interruptions_resume_from_server_offset(self):
        # A stalled attempt, then many drops that each make progress.
        self.server.failures = [(-1, 0), (423, 0), (502, 10)] + [(-1, 7)] * 6
        result = self.upload()
        self.assertEqual(self.server.data, self.content)
        self.assertEqual(result['bytes_uploaded'], len(self.content))

    def test_stalled_upload_reports_id_and_can_be_resumed(self):
        self.server.failures = [(502, 100)] + [(502, 0)] * 4
        with self.assertRaisesRegex(ManifoldError, 'Upload ID: abc123') as caught:
            self.upload()
        self.assertEqual((caught.exception.result['upload_id'], caught.exception.result['changed']), ('abc123', True))
        self.assertEqual(self.server.images, [])
        self.assertTrue(self.upload(upload_id='abc123')['completed'])
        self.assertEqual(self.server.data, self.content)
        self.assertEqual(sum(call[:2] == ('POST', UPLOAD_PATH) for call in self.server.calls), 1)

    def test_waits_for_import_and_reports_image_errors(self):
        clock = 'ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time.sleep'
        self.server.states = [4, 4, 1]
        with patch(clock):
            self.assertEqual(self.upload()['image_state'], 1)
        self.server.images, self.server.data, self.server.states = [], b'', [4, 5]
        with patch(clock), self.assertRaisesRegex(ManifoldError, 'error state'):
            self.upload()

    def test_permanent_errors_are_not_retried(self):
        self.server.failures = [(403, 0)]
        with self.assertRaises(ManifoldError):
            self.upload()
        self.sleep.assert_not_called()

    def test_failed_registration_is_not_replayed_but_keeps_upload(self):
        self.server.image_error = ManifoldError('failed', status=500)
        with self.assertRaises(ManifoldError) as caught:
            self.upload()
        result = caught.exception.result
        self.assertEqual((result['upload_id'], result['outcome_unknown'], result['pending_action']), ('abc123', True, 'create'))
        self.assertEqual(sum(call[1] == '/v2/cloud/image' for call in self.server.calls), 1)
        self.server.image_error = None
        self.assertEqual(self.upload(upload_id='abc123')['bytes_uploaded'], 0)

    def test_changed_source_is_never_registered(self):
        original = self.server.exchange

        def touch(*args, **kwargs):
            os.utime(self.src, ns=(1, 1))
            return original(*args, **kwargs)
        self.server.exchange = touch
        with self.assertRaisesRegex(ManifoldError, 'src changed'):
            self.upload()
        self.assertEqual(self.server.images, [])

    def test_resume_requires_same_size(self):
        self.server.size = 1
        with self.assertRaisesRegex(ManifoldError, 'different size'):
            self.upload(upload_id='abc123')

    def test_check_mode_validates_without_uploading(self):
        result = self.upload(check_mode=True)
        self.assertEqual((result['changed'], result['submitted'], result['actions']), (True, False, ['upload', 'create']))
        self.assertEqual(self.server.calls, [])

    def test_invalid_input_and_responses_fail_before_transfer(self):
        for params in (dict(name=' '), dict(upload_id='../x'), dict(chunk_size=0), dict(attributes={'path': '/etc/x'}),
                       dict(src=self.src + '-missing'), dict(src=os.path.dirname(self.src)), dict(src=os.devnull)):
            with self.subTest(params=params), self.assertRaises(ManifoldError):
                self.upload(**params)
        self.server.staging = ''
        with self.assertRaisesRegex(ManifoldError, 'staging'):
            self.upload()
        self.assertEqual(self.server.calls, [])
        self.server.location = ''
        with self.assertRaisesRegex(ManifoldError, 'identifier'):
            self.upload(staging_dir='/staging')

    def test_client_exchange_renews_login_and_keeps_headers(self):
        client = ManifoldClient('https://cloud.example.com', 'admin', 'secret')
        client.token = 'old'
        accepted = io.BytesIO(b'')
        accepted.headers = {'Upload-Offset': '3'}
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=[
                HTTPError('', 401, '', {}, None), io.BytesIO(b'{"token": "new"}'), accepted]) as transport:
            headers = client.exchange(UPLOAD_PATH + '/a', 'PATCH', {'Upload-Offset': '0'}, b'abc')
        self.assertEqual(headers['Upload-Offset'], '3')
        sent = transport.call_args.kwargs
        self.assertEqual((sent['data'], sent['headers']), (b'abc', {'Upload-Offset': '0', 'Authorization': 'token new'}))


if __name__ == '__main__':
    unittest.main()
