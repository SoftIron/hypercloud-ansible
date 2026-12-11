"""Unit tests for pure HyperCloud inventory helpers."""
import unittest
from unittest.mock import Mock
from ansible_collections.hypercloud.ansible.plugins.inventory import hypercloud as plugin
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.inventory_data import (
    cache_key, endpoint_key, field, project, redact, selected, stable_name, validate_policy,
)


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


class InventoryDataTests(unittest.TestCase):
    def test_nested_secrets_and_context_are_removed_without_mutating_input(self):
        record = dict(id=0, name='web', template_text='PASSWORD=secret', password='secret',
                      template=dict(context={'SSH_PUBLIC_KEY': 'public', 'START_SCRIPT_BASE64': 'secret'},
                                    values={'ENV': 'prod', 'DB_PASSWORD': 'secret', 'ApiToken': 'secret', 'accessKey': 'secret'}),
                      nic=[dict(ip='192.0.2.2', credentials={'password': 'secret'})])
        clean = redact(record)
        self.assertNotIn('secret', str(clean))
        self.assertEqual(clean['template'], {'values': {'ENV': 'prod'}})
        self.assertEqual(clean['nic'], [{'ip': '192.0.2.2'}])
        self.assertIn('context', record['template'])

    def test_projection_allowlist_cannot_reintroduce_credentials(self):
        record = dict(id=0, name='web', ip='192.0.2.2', template={'values': {'ENV': 'prod', 'PASSWORD': 'secret'}})
        clean = project(record, ['template.values.ENV', 'template.values.PASSWORD'], ['template.values.ENV'])
        self.assertEqual(clean, {'id': 0, 'name': 'web', 'template': {'values': {}}})
        self.assertNotIn('ip', clean)
        with self.assertRaises(ManifoldError):
            project(record, exclude=['id'])

    def test_exact_filters_are_and_across_fields_or_across_values(self):
        record = dict(id=0, name='web', state='active', template={'values': {'ENV': 'prod'}})
        self.assertTrue(selected(record, {'id': '0', 'state': ['off', 'active'], 'template.values.ENV': 'prod'}))
        self.assertFalse(selected(record, {'template.values.ENV': 'dev'}))
        self.assertFalse(selected(record, {'missing': None}))
        self.assertFalse(selected(record, {'id': False}))
        self.assertEqual(field({'nic': [{'ip': '192.0.2.2'}]}, 'nic.0.ip'), '192.0.2.2')

    def test_stable_identity_survives_names_order_and_equivalent_endpoint_urls(self):
        a = endpoint_key('https://CLOUD.example.com:443/')
        self.assertEqual(a, endpoint_key('https://cloud.example.com'))
        self.assertNotEqual(a, endpoint_key('https://other.example.com'))
        self.assertNotEqual(a, endpoint_key('https://cloud.example.com:444'))
        self.assertNotEqual(stable_name(a, 'vm', 0), stable_name(a, 'host', 0))
        self.assertEqual(stable_name(a, 'vm', 0), stable_name(a, 'vm', 0))

    def test_cache_key_is_scoped_by_source_endpoint_principal_and_policy(self):
        base = cache_key('source', 'https://cloud.example.com', 'user', None, {'include_fields': []})
        for source, url, user, token, policy in (
                ('other', 'https://cloud.example.com', 'user', None, {'include_fields': []}),
                ('source', 'https://other.example.com', 'user', None, {'include_fields': []}),
                ('source', 'https://cloud.example.com', 'other', None, {'include_fields': []}),
                ('source', 'https://cloud.example.com', None, 'secret-token', {'include_fields': []}),
                ('source', 'https://cloud.example.com', 'user', None, {'include_fields': ['state']})):
            self.assertNotEqual(base, cache_key(source, url, user, token, policy))
        self.assertNotIn('secret-token', cache_key('source', 'https://cloud.example.com', None, 'secret-token', {}))

    def test_invalid_export_and_filter_policies_fail_before_api_reads(self):
        valid = dict(include_fields=[], exclude_fields=[], vm_filters={}, host_filters={})
        for changed in ({'include_fields': ['template.nic.0']}, {'exclude_fields': ['id']},
                        {'vm_filters': {'state': []}}, {'vm_filters': {'state': {'bad': 'shape'}}}):
            with self.subTest(changed=changed), self.assertRaises(ManifoldError):
                validate_policy(dict(valid, **changed), ['ip'])
        validate_policy(valid, ['template.nic.0.ip'])

    def test_invalid_cache_envelopes_are_refetched(self):
        for value in ({}, {'schema': 1, 'vm': None, 'host': []},
                      {'schema': 1, 'vm': [{'id': 0}, {'id': 0}], 'host': []}):
            self.assertFalse(plugin.InventoryModule._valid_cache(value))
        self.assertTrue(plugin.InventoryModule._valid_cache({'schema': 1, 'vm': [{'id': 0}], 'host': []}))

    def test_filtered_projected_records_are_the_only_cache_candidates(self):
        inventory = plugin.InventoryModule()
        options = dict(include_vms=True, include_hosts=False, strict=True, vm_filters={'state': 'active'},
                       include_fields=['state'], exclude_fields=[])
        inventory.get_option = options.get
        client = Mock()
        client.collection.return_value = [dict(id=0, name='web', state='active', password='secret'), dict(id=1, state='off')]
        self.assertEqual(inventory._read_records(client), {'vm': [dict(id=0, name='web', state='active')], 'host': []})
        client.collection.return_value = [dict(id=0), dict(id=0)]
        with self.assertRaises(plugin.AnsibleParserError):
            inventory._read_records(client)


class InventoryIdentityTests(unittest.TestCase):
    def populate(self, data, endpoint='endpoint', mode='id', inventory=None):
        from ansible.inventory.data import InventoryData
        result = plugin.InventoryModule()
        result.inventory = inventory or InventoryData()
        result.endpoint = endpoint
        settings = dict(include_vms=True, include_hosts=True, hostname_format=mode, address_fields=[], compose={},
                        groups={}, keyed_groups=[], strict=True)
        result.get_option = settings.get
        result._populate(data)
        return result.inventory

    def test_duplicate_names_get_order_independent_suffixes_for_both_types(self):
        data = {'vm': [{'id': 0, 'name': 'same'}, {'id': 1, 'name': 'same'}], 'host': [{'id': 0, 'name': 'same'}]}
        first = self.populate(data, mode='name')
        second = self.populate({'vm': list(reversed(data['vm'])), 'host': data['host']}, mode='name')
        self.assertEqual(set(first.hosts), set(second.hosts))
        self.assertEqual(len(first.hosts), 3)
        self.assertTrue(all(name.startswith('same__hc_') for name in first.hosts))

    def test_renames_do_not_change_stable_ids_and_other_endpoints_do_not_merge(self):
        first = self.populate({'vm': [{'id': 0, 'name': 'before'}], 'host': []})
        renamed = self.populate({'vm': [{'id': 0, 'name': 'after'}], 'host': []})
        self.assertEqual(set(first.hosts), set(renamed.hosts))
        both = self.populate({'vm': [{'id': 0, 'name': 'after'}], 'host': []}, endpoint='other', inventory=first)
        self.assertEqual(len(both.hosts), 2)


if __name__ == '__main__':
    unittest.main()
