"""Offline behavior tests; the Ansible boundary and HTTP transport are mocked."""
import base64
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch


# Allow these tests to run before ansible-core is installed.
if importlib.util.find_spec('ansible') is None:
    for name in ('ansible', 'ansible.module_utils', 'ansible.module_utils.basic', 'ansible.module_utils.urls'):
        sys.modules[name] = types.ModuleType(name)
    sys.modules['ansible.module_utils.basic'].AnsibleModule = Mock()
    sys.modules['ansible.module_utils.urls'].fetch_url = Mock()

spec = importlib.util.spec_from_file_location('hypercloud_vm', Path(__file__).resolve().parents[1] / 'library/hypercloud_vm.py')
vm_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vm_module)


class Result(Exception):
    def __init__(self, data):
        self.data = data


class FakeModule:
    def __init__(self, **params):
        self.params = dict(api_url='https://cloud.example.com', username='admin', password='secret',
                           token=None, timeout=30, validate_certs=True, state='info', force=False,
                           vm_id=None, name=None)
        self.params.update(params)
        self.check_mode = False
        self.no_log_values = set()

    def fail_json(self, **data):
        raise Result(dict(failed=True, **data))

    def exit_json(self, **data):
        raise Result(data)


def reply(payload, status=200):
    return io.BytesIO(json.dumps(payload).encode()) if payload is not None else None, {'status': status}


class HypercloudTests(unittest.TestCase):
    def run_main(self, module, responses):
        with patch.object(vm_module, 'AnsibleModule', return_value=module), patch.object(vm_module, 'fetch_url', side_effect=responses) as fetch:
            with self.assertRaises(Result) as caught:
                vm_module.main()
        return caught.exception.data, fetch

    def test_login_and_list(self):
        module = FakeModule()
        result, fetch = self.run_main(module, [reply({'token': 'issued-token'}), reply({'instances': [{'id': 0, 'name': 'web'}]})])
        self.assertFalse(result['changed'])
        self.assertEqual(result['vms'][0]['id'], 0)
        self.assertEqual(fetch.call_args_list[0].args[1], 'https://cloud.example.com/manifold-api/login')
        basic = base64.b64encode(b'admin:secret').decode()
        self.assertEqual(fetch.call_args_list[0].kwargs['headers']['Authorization'], 'Basic ' + basic)
        self.assertEqual(fetch.call_args_list[1].kwargs['headers']['Authorization'], 'token issued-token')
        self.assertIn('issued-token', module.no_log_values)

    def test_exact_name_filter_and_empty_list(self):
        for vms in ([], [{'name': 'web'}, {'name': 'web-2'}]):
            result, unused = self.run_main(FakeModule(token='t', username=None, password=None, name='web'), [reply({'instances': vms})])
            self.assertEqual(result['vms'], [vm for vm in vms if vm['name'] == 'web'])

    def test_power_actions(self):
        for state, force, action in [('running', False, 'resume'), ('poweredoff', False, 'poweroff'),
                                     ('poweredoff', True, 'poweroff-hard'), ('stopped', False, 'stop'),
                                     ('rebooted', False, 'reboot'), ('rebooted', True, 'reboot-hard')]:
            vm = {'id': 0, 'state': 'poweroff' if state == 'running' else 'active', 'lcm_state': 'running'}
            module = FakeModule(token='t', username=None, password=None, vm_id=0, state=state, force=force)
            result, fetch = self.run_main(module, [reply({'instance': vm}), reply(None, 204)])
            self.assertTrue(result['changed'])
            self.assertEqual(result['action'], action)
            self.assertEqual(fetch.call_args.args[1], 'https://cloud.example.com/manifold-api/v2/cloud/instance/0/action')
            self.assertEqual(fetch.call_args.kwargs['method'], 'PATCH')
            self.assertEqual(json.loads(fetch.call_args.kwargs['data']), {'action': action})

    def test_unchanged_and_check_mode_never_patch(self):
        for desired, actual, check, changed in [('running', 'active', False, False), ('poweredoff', 'poweroff', False, False),
                                                ('stopped', 'stopped', False, False), ('running', 'poweroff', True, True),
                                                ('rebooted', 'active', True, True)]:
            module = FakeModule(token='t', username=None, password=None, vm_id=7, state=desired)
            module.check_mode = check
            result, fetch = self.run_main(module, [reply({'instance': {'state': actual, 'lcm_state': 'running'}})])
            self.assertEqual(result['changed'], changed)
            self.assertEqual(fetch.call_count, 1)

    def test_transitional_and_numeric_states_rejected(self):
        for state, lcm in [('active', 'boot'), (3, 3), ('pending', 'lcm_init')]:
            result, fetch = self.run_main(FakeModule(token='t', username=None, password=None, vm_id=1, state='running'),
                                          [reply({'instance': {'state': state, 'lcm_state': lcm}})])
            self.assertTrue(result['failed'])
            self.assertEqual(fetch.call_count, 1)

    def test_reauthenticate_once(self):
        result, fetch = self.run_main(FakeModule(), [reply({'token': 'old'}), reply(None, 401), reply({'token': 'new'}), reply({'instances': []})])
        self.assertFalse(result['changed'])
        self.assertEqual(fetch.call_count, 4)
        result, fetch = self.run_main(FakeModule(), [reply({'token': 'old'}), reply(None, 401), reply({'token': 'new'}), reply(None, 401)])
        self.assertTrue(result['failed'])
        self.assertEqual(fetch.call_count, 4)

    def test_bad_response_and_not_found_fail(self):
        for response in (reply({'wrong': []}), reply(None, 404), reply(None, 401), (io.BytesIO(b'not json'), {'status': 200})):
            result, fetch = self.run_main(FakeModule(token='t', username=None, password=None), [response])
            self.assertTrue(result['failed'])
            self.assertEqual(fetch.call_count, 1)

    def test_invalid_parameters_do_not_contact_api(self):
        for params in ({'state': 'running'}, {'force': True}, {'timeout': 0}, {'vm_id': -1},
                       {'api_url': 'http://cloud.example.com'}, {'api_url': 'https://cloud.example.com/manifold-api'}):
            result, fetch = self.run_main(FakeModule(**params), [])
            self.assertTrue(result['failed'])
            fetch.assert_not_called()

    def test_transport_error_explains_certificate_failure(self):
        result, unused = self.run_main(FakeModule(token='t', username=None, password=None),
                                       [(None, {'status': -1, 'msg': 'Request failed: CERTIFICATE_VERIFY_FAILED: self-signed certificate'})])
        self.assertTrue(result['failed'])
        self.assertEqual(result['status'], -1)
        self.assertIn('CERTIFICATE_VERIFY_FAILED', result['msg'])
        self.assertIn('validate_certs: false', result['msg'])

    def test_transport_error_redacts_encoded_login_credentials(self):
        basic = base64.b64encode(b'admin:secret').decode()
        result, unused = self.run_main(FakeModule(), [(None, {'status': -1, 'msg': 'Unexpected error with ' + basic})])
        self.assertNotIn(basic, result['msg'])
        self.assertIn('[REDACTED]', result['msg'])


if __name__ == '__main__':
    unittest.main()
