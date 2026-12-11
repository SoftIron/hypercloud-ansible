"""Unit tests for pure HyperCloud inventory helpers."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest


if 'ansible' not in sys.modules:
    sys.modules['ansible'] = types.ModuleType('ansible')
    sys.modules['ansible.errors'] = types.ModuleType('ansible.errors')
    sys.modules['ansible.errors'].AnsibleError = Exception
    sys.modules['ansible.errors'].AnsibleParserError = Exception
    sys.modules['ansible.plugins'] = types.ModuleType('ansible.plugins')
    sys.modules['ansible.plugins.inventory'] = types.ModuleType('ansible.plugins.inventory')
    sys.modules['ansible.plugins.inventory'].BaseInventoryPlugin = object


spec = importlib.util.spec_from_file_location('hypercloud_inventory', Path(__file__).resolve().parents[1] / 'inventory_plugins/hypercloud_inventory.py')
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


class InventoryHelperTests(unittest.TestCase):
    def test_address_prefers_explicit_top_level_value(self):
        self.assertEqual(plugin.connection_address({'ip': '192.0.2.10', 'nics': [{'ip': '192.0.2.11'}]}), '192.0.2.10')

    def test_address_accepts_nested_nics(self):
        self.assertEqual(plugin.connection_address({'nics': [{'ipv4': '198.51.100.7'}]}), '198.51.100.7')

    def test_flatten_keeps_scalar_values_and_nested_object_keys(self):
        self.assertEqual(plugin.scalar_fields({'id': 7, 'capacity': {'cpu': 4}, 'nics': []}, 'hypercloud_vm_'),
                         {'hypercloud_vm_id': 7, 'hypercloud_vm_capacity_cpu': 4})

    def test_group_names_are_safe(self):
        self.assertEqual(plugin.safe_group('Ready / West'), 'ready___west')


if __name__ == '__main__':
    unittest.main()
