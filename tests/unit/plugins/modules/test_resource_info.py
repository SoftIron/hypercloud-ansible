"""Verify the singular list envelopes used by template and datastore APIs."""
import unittest
from unittest.mock import Mock

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import resource_records, scoped


class ResourceTests(unittest.TestCase):
    def test_list_and_single_envelopes_for_all_resources(self):
        for kind, plural in (('template', 'template'), ('datastore', 'datastore'), ('network', 'networks'), ('image', 'images')):
            client = Mock()
            record = dict(id=0, name='base', uid=1, gid=2)
            client.request.return_value = {plural: [record]}
            self.assertEqual(resource_records(client, kind), [record])
            self.assertEqual(client.request.call_args.args[0], '/v2/cloud/' + kind)
            client.request.return_value = {kind: record}
            self.assertEqual(resource_records(client, kind, 0), [record])
            self.assertEqual(client.request.call_args.args[0], '/v2/cloud/' + kind + '/0')

    def test_wrong_envelope_and_non_objects_fail(self):
        for payload in ({'templates': []}, {'template': {}}, {'template': ['bad']}):
            client = Mock()
            client.request.return_value = payload
            with self.assertRaises(ManifoldError):
                resource_records(client, 'template')

    def test_scope_supports_both_api_owner_field_spellings(self):
        records = [dict(id=1, name='base', uid=7, gid=8), dict(id=2, name='base', user_id=9, group_id=8)]
        self.assertEqual(scoped(records, 'base', user_id=7, group_id=8), [records[0]])
        self.assertEqual(scoped(records, 'Base'), [])
