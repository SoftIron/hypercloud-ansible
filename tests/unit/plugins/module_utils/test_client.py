"""Transport contracts shared by both Ansible adapters."""
import base64
import io
import json
import unittest
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


def reply(payload):
    return io.BytesIO(json.dumps(payload).encode())


class ClientTests(unittest.TestCase):
    def test_login_refresh_once_and_secure_transport(self):
        secrets = set()
        client = ManifoldClient('https://cloud.example.com', 'admin', 'secret', register_secret=secrets.add)
        unauthorized = HTTPError('https://cloud.example.com', 401, '', {}, None)
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=[
            reply({'token': 'old'}), unauthorized, reply({'token': 'new'}), reply({'instances': []})
        ]) as transport:
            self.assertEqual(client.vms(), [])
        self.assertEqual(transport.call_count, 4)
        self.assertTrue({'old', 'new', base64.b64encode(b'admin:secret').decode()} <= secrets)
        options = transport.call_args.kwargs
        self.assertTrue(options['validate_certs'])
        self.assertFalse(options['use_netrc'])
        self.assertEqual(options['follow_redirects'], 'none')
        self.assertEqual(options['unredirected_headers'], ['Authorization'])
        self.assertEqual(options['headers']['Authorization'], 'token new')

    def test_token_auth_does_not_refresh(self):
        client = ManifoldClient('https://cloud.example.com', token='private')
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=HTTPError('', 401, '', {}, None)) as transport:
            with self.assertRaises(ManifoldError) as caught:
                client.vms()
        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(transport.call_count, 1)

    def test_transport_failure_redacts_secrets_and_does_not_replay_mutation(self):
        client = ManifoldClient('https://cloud.example.com', token='private')
        failure = URLError('private certificate failure')
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=failure) as transport:
            with self.assertRaises(ManifoldError) as caught:
                client.request('/v2/cloud/instance/1/action', method='PATCH', body={'action': 'resume'})
        self.assertNotIn('private', str(caught.exception))
        self.assertIn('validate_certs: false', str(caught.exception))
        self.assertEqual(transport.call_count, 1)

    def test_http_errors_include_the_redacted_server_message(self):
        client = ManifoldClient('https://cloud.example.com', token='private')
        client.remember_secret('line one\nline two')
        cases = (
            (b'{"error": "[one.user.allocate] bad private\\n value", "details": ["x"]}',
             " Server message: [one.user.allocate] bad [REDACTED] value; ['x']"),
            (b'failed: line one\nline two\x1b[0m', ' Server message: failed: [REDACTED] [0m'),
            (b'<html>private</html>', ''), (b'', ''), (b'{}', ''), (b'\xff' * 600, ' Server message: ' + '\ufffd' * 500 + '...'),
        )
        for body, expected in cases:
            failure = HTTPError('', 500, '', {}, io.BytesIO(body))
            with self.subTest(body=body[:40]), patch(
                    'ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=failure):
                with self.assertRaises(ManifoldError) as caught:
                    client.request('/v2/cloud/user', method='POST', body={})
                self.assertEqual(str(caught.exception), 'Manifold POST /v2/cloud/user failed (HTTP 500).' + expected)
                self.assertEqual(caught.exception.status, 500)

    def test_empty_and_malformed_mutation_responses(self):
        client = ManifoldClient('https://cloud.example.com', token='t')
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', return_value=io.BytesIO(b'')):
            self.assertIsNone(client.request('/action', method='PATCH'))
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', return_value=io.BytesIO(b'bad json')):
            with self.assertRaises(ManifoldError) as caught:
                client.request('/action', method='PATCH')
        self.assertTrue(caught.exception.changed)

    def test_invalid_configuration_does_not_contact_api(self):
        for options in ({'api_url': 'http://example.com', 'token': 't'},
                        {'api_url': 'https://example.com:nope', 'token': 't'},
                        {'api_url': 'https://example.com', 'token': 't', 'username': 'u'},
                        {'api_url': 'https://example.com', 'token': 't', 'timeout': 0},
                        {'api_url': 'https://example.com'}):
            with self.subTest(options=options), self.assertRaises(ManifoldError):
                ManifoldClient(**options)

    def test_null_lists_are_empty_but_missing_and_malformed_envelopes_fail(self):
        client = ManifoldClient('https://cloud.example.com', token='t')
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', return_value=reply({'instances': None})):
            self.assertEqual(client.vms(), [])
        for payload in ({}, {'instances': {}}, {'instances': [None]}):
            with self.subTest(payload=payload), patch(
                    'ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', return_value=reply(payload)):
                with self.assertRaises(ManifoldError):
                    client.vms()

    def test_signaled_partial_pages_fail_instead_of_silently_losing_records(self):
        from ansible_collections.hypercloud.ansible.plugins.module_utils.envelopes import collection_records
        for metadata in ({'next': '/page/2'}, {'pagination': {'has_more': True}}, {'total_count': 2}):
            with self.subTest(metadata=metadata), self.assertRaises(ManifoldError):
                collection_records(dict(instances=[{'id': 0}], **metadata), 'instances')
        self.assertEqual(collection_records({'instances': [{'id': 0}], 'total_count': 1}, 'instances'), [{'id': 0}])


class DeadlineTests(unittest.TestCase):
    def test_authentication_and_refresh_share_remaining_budget(self):
        from unittest.mock import Mock
        client = ManifoldClient('https://cloud.example.com', username='admin', password='secret', timeout=30)
        deadline = Mock()
        deadline.remaining.side_effect = [5, 4, 3, 2]
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url', side_effect=[
            reply({'token': 'old'}), HTTPError('', 401, '', {}, None), reply({'token': 'new'}), reply({'instance': {'id': 7}})
        ]) as transport:
            self.assertEqual(client.vms(7, deadline=deadline), [{'id': 7}])
        self.assertEqual([call.kwargs['timeout'] for call in transport.call_args_list], [5, 4, 3, 2])

    def test_expired_budget_never_sends_a_request(self):
        from unittest.mock import Mock
        from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import WaitTimeout
        client = ManifoldClient('https://cloud.example.com', token='t')
        deadline = Mock()
        deadline.remaining.side_effect = WaitTimeout('expired')
        with patch('ansible_collections.hypercloud.ansible.plugins.module_utils.client.open_url') as transport:
            with self.assertRaises(WaitTimeout):
                client.vms(7, deadline=deadline)
        transport.assert_not_called()
