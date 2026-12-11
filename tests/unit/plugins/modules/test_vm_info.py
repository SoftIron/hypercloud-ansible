"""Dedicated discovery never submits a power action, including in check mode."""
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.modules import vm_info


class Result(Exception):
    def __init__(self, data):
        self.data = data


class InfoTests(unittest.TestCase):
    def run_info(self, records, **params):
        module = Mock()
        module.params = dict(api_url='https://cloud.example.com', username=None, password=None, token='t',
                             validate_certs=True, timeout=30, vm_id=None, name=None)
        module.params.update(params)
        module.check_mode = True

        def result(**data):
            raise Result(data)

        module.fail_json.side_effect = result
        module.exit_json.side_effect = result
        with patch.object(vm_info, 'AnsibleModule', return_value=module), patch.object(vm_info, 'ManifoldClient') as client:
            client.return_value.vms.return_value = records
            with self.assertRaises(Result) as caught:
                vm_info.main()
        return caught.exception.data, client

    def test_exact_name_filter_preserves_multiple_matches_and_empty_results(self):
        for records in ([], [{'id': 1, 'name': 'web'}, {'id': 2, 'name': 'web'}, {'id': 3, 'name': 'WEB'}]):
            result, client = self.run_info(records, name='web')
            self.assertFalse(result['changed'])
            self.assertEqual(result['vms'], [record for record in records if record['name'] == 'web'])
            client.return_value.request.assert_not_called()

    def test_id_zero_and_negative_id(self):
        result, client = self.run_info([{'id': 0}], vm_id=0)
        client.return_value.vms.assert_called_once_with(0)
        self.assertEqual(result['vms'], [{'id': 0}])
        result, client = self.run_info([], vm_id=-1)
        client.assert_not_called()
        self.assertIn('nonnegative', result['msg'])

    def test_api_failure_is_unchanged(self):
        module = Mock()
        module.params = dict(api_url='https://cloud.example.com', username=None, password=None, token='t',
                             validate_certs=True, timeout=30, vm_id=7, name=None)

        def fail(**data):
            raise Result(data)

        module.fail_json.side_effect = fail
        with patch.object(vm_info, 'AnsibleModule', return_value=module), patch.object(vm_info, 'ManifoldClient') as client:
            client.return_value.vms.side_effect = ManifoldError('missing', status=404)
            with self.assertRaises(Result) as caught:
                vm_info.main()
        self.assertFalse(caught.exception.data['changed'])
        self.assertEqual(caught.exception.data['status'], 404)
