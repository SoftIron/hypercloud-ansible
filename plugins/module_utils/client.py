# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Manifold transport shared by modules and inventory; no AnsibleModule dependency."""

import base64
import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from ansible.module_utils.urls import open_url

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.envelopes import collection_records


class ManifoldClient:
    def __init__(self, api_url, username=None, password=None, token=None,
                 validate_certs=True, timeout=30, register_secret=None):
        try:
            parsed = urlsplit(api_url or '')
            parsed.port  # Validate an explicitly supplied port.
        except ValueError:
            raise ManifoldError('api_url must be a valid HTTPS server URL')
        if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or
                parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
            raise ManifoldError('api_url must be an HTTPS server URL with an optional port and no credentials or API path')
        if timeout <= 0:
            raise ManifoldError('timeout must be positive')
        if token and (username or password):
            raise ManifoldError('token is mutually exclusive with username and password')
        if not token and not (username and password):
            raise ManifoldError('set token, or both username and password')
        self.base_url = api_url.rstrip('/') + '/manifold-api'
        self.username, self.password, self.token = username, password, token
        self.validate_certs, self.timeout = validate_certs, timeout
        self.cookies = CookieJar()
        self._register_secret = register_secret
        self._secrets = set()
        for secret in (password, token):
            self.remember_secret(secret)

    def remember_secret(self, secret):
        if secret:
            self._secrets.add(secret)
            if self._register_secret:
                self._register_secret(secret)

    def _redact(self, message):
        for secret in sorted(self._secrets, key=len, reverse=True):
            message = message.replace(secret, '[REDACTED]')
        return message

    def request(self, path, method='GET', body=None, login=False, retry=True, deadline=None):
        headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
        if login:
            encoded = base64.b64encode(('{}:{}'.format(self.username, self.password)).encode()).decode('ascii')
            self.remember_secret(encoded)
            headers['Authorization'] = 'Basic ' + encoded
        else:
            if not self.token:
                self.login(deadline=deadline)
            headers['Authorization'] = 'token ' + self.token
        request_timeout = min(self.timeout, deadline.remaining()) if deadline is not None else self.timeout
        response = None
        try:
            response = open_url(
                self.base_url + path, method=method, headers=headers,
                data=json.dumps(body) if body is not None else None,
                timeout=request_timeout, validate_certs=self.validate_certs,
                cookies=self.cookies, follow_redirects='none',
                unredirected_headers=['Authorization'], use_netrc=False,
            )
            raw = response.read()
        except HTTPError as exc:
            status = exc.code
            try:
                detail = exc.read().decode('utf-8', 'replace').strip()
            except (OSError, ValueError):
                detail = ''
            exc.close()
            if status == 401 and not login and retry and self.username:
                self.login(deadline=deadline)
                return self.request(path, method, body, retry=False, deadline=deadline)
            message = 'Manifold {} {} failed (HTTP {}).'.format(method, path, status)
            if detail:
                # The body carries the API's own explanation (e.g. name collisions).
                message += ' ' + self._redact(detail[:500])
            raise ManifoldError(message, status=status)
        except (URLError, OSError, ValueError) as exc:
            detail = self._redact(str(exc))
            message = 'Manifold {} {} failed (HTTP -1). {}'.format(method, path, detail)
            if 'certificate' in detail.lower() or 'cert_verify' in detail.lower():
                message += ' Check server certificate trust; for a trusted self-signed lab, set validate_certs: false.'
            raise ManifoldError(message, status=-1)
        finally:
            if response is not None:
                response.close()
        if not raw:
            if method == 'GET':
                raise ManifoldError('Manifold returned an empty response for ' + path)
            return None
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError):
            raise ManifoldError('Manifold returned invalid JSON for ' + path, changed=method != 'GET')

    def login(self, deadline=None):
        payload = self.request('/login', login=True, deadline=deadline)
        token = payload.get('token') if isinstance(payload, dict) else None
        if not isinstance(token, str) or not token:
            raise ManifoldError('Manifold login response did not contain a token')
        self.token = token
        self.remember_secret(token)

    def collection(self, path, key, deadline=None):
        payload = self.request(path, deadline=deadline)
        return collection_records(payload, key)

    def vms(self, vm_id=None, deadline=None):
        if vm_id is None:
            records = self.collection('/v2/cloud/instance', 'instances', deadline=deadline)
            if all(isinstance(vm, dict) for vm in records):
                return records
        else:
            payload = self.request('/v2/cloud/instance/' + str(vm_id), deadline=deadline)
            record = payload.get('instance') if isinstance(payload, dict) else None
            if isinstance(record, dict):
                return [record]
        raise ManifoldError('Unexpected Manifold response: expected ' + ('instance' if vm_id is not None else 'instances'))
