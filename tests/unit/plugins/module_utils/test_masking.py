"""Free-form values stay hidden without corrupting unrelated results."""
import unittest
from unittest.mock import Mock

from ansible.module_utils.common.parameters import remove_values

from ansible_collections.hypercloud.ansible.plugins.module_utils.masking import HIDDEN, release_common_values
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import Operation


class MaskingTests(unittest.TestCase):
    def module(self, **params):
        spec = {name: dict(no_log=name != 'name') for name in params}
        secrets = {'10', 'YES', '7', 'keepalived-secret', '12345678', 'hunter2'}
        return Mock(params=params, argument_spec=spec, no_log_values=secrets)

    def test_common_values_do_not_mask_identifiers(self):
        attributes = dict(SIZE=10, FLAG='YES', NIC=[dict(PASSWORD='keepalived-secret', PIN='12345678')])
        module = self.module(attributes=attributes, password='hunter2', token='7', name='x')
        params = release_common_values(module)
        self.assertEqual(params['attributes'], attributes)
        self.assertEqual((module.params['attributes'], module.params['name']), (HIDDEN, 'x'))
        # A short credential is never released, even when an attribute has the same value.
        self.assertEqual(module.no_log_values, {'7', 'keepalived-secret', '12345678', 'hunter2'})
        self.assertEqual(remove_values({'resource_id': 109}, module.no_log_values), {'resource_id': 109})

    def test_operations_register_only_maskable_values(self):
        client = Mock()
        Operation(client, dict(attributes=dict(A=1, B='2', C='long secret'), args='3', target_password='pw'))
        self.assertEqual({call.args[0] for call in client.remember_secret.call_args_list}, {'long secret', 'pw'})


if __name__ == '__main__':
    unittest.main()
