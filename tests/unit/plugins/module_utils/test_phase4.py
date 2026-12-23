"""Phase 4 verified endpoint, idempotency, and failure contracts."""
import copy
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import OperationError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_crud import ResourceOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.vm_children import ChildOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.administration import AdminOperation, ACLOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import RESOURCE_KEYS, RESOURCE_PATHS, resource_records
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_info import safe_user
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import normalize, matches, render, resource_tree


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def parent(**template):
    fields = dict(disk=[], nic=[], snapshot=[], sched_action=[])
    fields.update(template)
    return dict(id=7, state='active', lcm_state='running', template=fields)


def record(kind, **extra):
    result = dict(id=3, name='example', user_id=1, group_id=2, uid=1, gid=2, template={'values': {'CUSTOM': 'old'}},
                  auth_driver='core', enabled=True, persistent=0, marketplace_id=4)
    result.update(extra)
    return result


class Phase4Tests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.clock = Clock()
        timer = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time', self.clock)
        timer.start()
        self.addCleanup(timer.stop)

    def p(self, **kwargs):
        return dict(wait=True, wait_timeout=4, poll_interval=1, **kwargs)

    def reads(self, kind, *records):
        single, plural = RESOURCE_KEYS[kind]
        values = []
        for item in records:
            values.append(item if isinstance(item, Exception) else {single: item})
        return values

    def test_normalization_escaping_vectors_and_managed_subset(self):
        value = normalize({'RULE': [{'PROTOCOL': 'TCP', 'RULE_TYPE': 'INBOUND'}], 'CUSTOM': 'bad"\nCPU=99'})
        text = render(value)
        self.assertIn('RULE = [ PROTOCOL = "TCP", RULE_TYPE = "INBOUND" ]', text)
        self.assertNotIn('\nCPU=99', text)
        tree = resource_tree({'name': 'example', 'template': {'rule': [{'protocol': 'TCP', 'rule_type': 'INBOUND', 'extra': 'ignored'}]}})
        self.assertTrue(matches(tree, {'RULE': [{'PROTOCOL': 'TCP'}]}))
        self.assertFalse(matches(tree, {'RULE': []}))
        for invalid in ({'A': 'one', 'a': 'two'}, {'BAD KEY': 'x'}, {'LIST': []}, {'X': None}):
            with self.subTest(invalid=invalid), self.assertRaises(ManifoldError):
                normalize(invalid)

    def test_all_resource_families_are_unchanged_when_managed_fields_match(self):
        for kind in ('template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app', 'user', 'group'):
            with self.subTest(kind=kind):
                self.client.reset_mock()
                self.client.request.side_effect = self.reads(kind, record(kind))
                result = ResourceOperation(self.client, self.p(resource_id=3, attributes={'CUSTOM': 'old'}), kind).run()
                self.assertFalse(result['changed'])
                self.assertTrue(result['completed'])
                self.assertEqual(self.client.request.call_args.kwargs.get('method', 'GET'), 'GET')

    def test_each_resource_create_uses_verified_method_envelope_and_payload(self):
        expected = {
            'template': ('template', 'data', 'template'), 'image': ('image', 'template', 'image'),
            'network': ('network', 'template', 'network'), 'security_group': ('security-group', 'template', 'security_group'),
            'router': ('router', 'template', 'router'), 'marketplace': ('market', 'template', 'market'),
            'marketplace_app': ('market/4/app', 'template', 'market_app'),
            'user': ('user', 'username', 'user'), 'group': ('group', 'name', 'group'),
        }
        for kind, (path, field, response) in expected.items():
            with self.subTest(kind=kind):
                self.client.reset_mock()
                single, plural = RESOURCE_KEYS[kind]
                self.client.request.side_effect = [{plural: []}, {response: 3}, {single: record(kind, template={'values': {}})},
                                                   {single: record(kind, template={'values': {}})}]
                params = self.p(name='example', datastore_id=0, market_id=4, target_password='secret', group_ids=[2])
                result = ResourceOperation(self.client, params, kind).run()
                call = self.client.request.call_args_list[1]
                self.assertEqual(call.args[0], '/v2/cloud/' + path)
                self.assertEqual(call.kwargs['method'], 'POST')
                self.assertIn(field, call.kwargs['body'])
                self.assertEqual(result['resource_id'], 3)
                self.assertTrue(result['completed'])

    def test_user_creation_requires_groups_and_sends_only_supplied_driver(self):
        for groups in (None, []):
            self.client.request.reset_mock()
            self.client.request.side_effect = [{'users': []}]
            with self.assertRaisesRegex(ManifoldError, 'group_ids'):
                ResourceOperation(self.client, dict(name='example', target_password='secret', group_ids=groups), 'user').run()
            self.assertEqual(self.client.request.call_count, 1)
        for extra, expected in ((dict(group_ids=[2], auth_driver=None), dict(gids=[2])),
                                (dict(group_ids=[2], auth_driver='ldap'), dict(gids=[2], auth='ldap'))):
            self.client.request.reset_mock()
            self.client.request.side_effect = [{'users': []}, {'user': 3}]
            ResourceOperation(self.client, dict(name='example', target_password='secret', wait=False, **extra), 'user').run()
            self.assertEqual(self.client.request.call_args.kwargs['body'], dict(username='example', password='secret', **expected))

    def test_all_resource_delete_paths_and_repeat_absence(self):
        for kind in ('template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app', 'user', 'group'):
            with self.subTest(kind=kind):
                self.client.reset_mock()
                self.client.request.side_effect = self.reads(kind, record(kind)) + [{}, ManifoldError('missing', status=404)]
                result = ResourceOperation(self.client, self.p(resource_id=3, state='absent'), kind).run()
                call = self.client.request.call_args_list[1]
                expected = RESOURCE_PATHS.get(kind, kind)
                self.assertEqual(call.args[0], '/v2/cloud/' + expected + '/3')
                self.assertEqual(call.kwargs['method'], 'DELETE')
                self.assertTrue(result['completed'])
                self.client.request.side_effect = [ManifoldError('missing', status=404)]
                result = ResourceOperation(self.client, self.p(resource_id=3, state='absent'), kind).run()
                self.assertFalse(result['changed'])

    def test_merge_update_and_rename_preserve_unmanaged_fields(self):
        before = record('template')
        after = record('template', name='new', template={'values': {'CUSTOM': 'new', 'UNMANAGED': 'keep'}})
        self.client.request.side_effect = self.reads('template', before) + [{}, {}] + self.reads('template', after)
        result = ResourceOperation(self.client, self.p(resource_id=3, name='new', attributes={'CUSTOM': 'new'}), 'template').run()
        self.assertEqual(result['actions'], ['update', 'rename'])
        self.assertEqual(self.client.request.call_args_list[1].kwargs['body'], {'data': 'CUSTOM = "new"', 'merge': True})

    def test_update_and_rename_use_published_routes(self):
        for kind in ('template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app', 'vm_group'):
            with self.subTest(kind=kind):
                self.client.reset_mock()
                after = record(kind, name='new', template={'values': {'CUSTOM': 'new'}})
                self.client.request.side_effect = self.reads(kind, record(kind)) + [{}, {}] + self.reads(kind, after)
                ResourceOperation(self.client, self.p(resource_id=3, name='new', attributes={'CUSTOM': 'new'}), kind).run()
                update, rename = self.client.request.call_args_list[1:3]
                root = '/v2/cloud/' + RESOURCE_PATHS.get(kind, kind) + '/3'
                self.assertEqual(update.args[0], root + ('/' if kind == 'marketplace_app' else ''))
                self.assertEqual(rename.args[0], root + ('/rename' if kind == 'security_group' else '/name'))

    def test_marketplace_app_parent_is_required_to_create_and_checked_when_supplied(self):
        self.client.request.side_effect = [{'applications': []}]
        with self.assertRaisesRegex(OperationError, 'market_id is required'):
            ResourceOperation(self.client, self.p(name='example'), 'marketplace_app').run()
        self.client.request.side_effect = self.reads('marketplace_app', record('marketplace_app'))
        with self.assertRaisesRegex(OperationError, 'does not belong'):
            ResourceOperation(self.client, self.p(resource_id=3, market_id=5, state='absent'), 'marketplace_app').run()

    def test_security_group_ownership_and_permissions_routes(self):
        cases = (('ownership', {'owner_id': 9}, 'chown'), ('permissions', {'permissions': {'owner_use': True}}, 'chmod'))
        for kind, params, route in cases:
            with self.subTest(kind=kind):
                self.client.reset_mock()
                before = record('security_group', permissions={'owner': {'use': False}})
                after = record('security_group', user_id=9, permissions={'owner': {'use': True}})
                self.client.request.side_effect = self.reads('security_group', before) + [{}] + self.reads('security_group', after)
                AdminOperation(self.client, self.p(resource_type='security_group', resource_id=3, **params), kind).run()
                self.assertEqual(self.client.request.call_args_list[1].args[0], '/v2/cloud/security-group/3/' + route)

    def test_clone_templates_images_and_security_groups(self):
        for kind, body in (('template', {'name': 'example', 'disk': True}), ('image', {'name': 'example', 'datastore': 0}),
                           ('security_group', {'name': 'example'})):
            self.client.reset_mock()
            single, plural = RESOURCE_KEYS[kind]
            self.client.request.side_effect = [{plural: []}, {single: record(kind, id=8)}, {single: 3},
                                               {single: record(kind)}, {single: record(kind)}]
            result = ResourceOperation(self.client, self.p(name='example', source_id=8, disk_copy=True, datastore_id=0), kind).run()
            call = self.client.request.call_args_list[2]
            self.assertEqual(call.args[0], '/v2/cloud/' + RESOURCE_PATHS.get(kind, kind) + '/8/clone')
            self.assertEqual(call.kwargs['body'], body)
            self.assertEqual(result['actions'], ['clone'])

    def test_name_collision_and_scope_fail_before_write(self):
        self.client.request.return_value = {'template': [record('template'), record('template', id=4)]}
        with self.assertRaises(OperationError):
            ResourceOperation(self.client, self.p(name='example'), 'template').run()
        self.assertEqual(self.client.request.call_count, 1)
        self.client.request.side_effect = self.reads('template', record('template'))
        with self.assertRaises(OperationError):
            ResourceOperation(self.client, self.p(resource_id=3, user_id=99), 'template').run()

    def test_creation_and_deletion_check_mode_never_write(self):
        self.client.request.return_value = {'template': []}
        result = ResourceOperation(self.client, self.p(name='example'), 'template', check_mode=True).run()
        self.assertTrue(result['changed'])
        self.assertFalse(result['submitted'])
        self.assertEqual(self.client.request.call_count, 1)
        self.client.request.side_effect = self.reads('template', record('template'))
        result = ResourceOperation(self.client, self.p(resource_id=3, state='absent'), 'template', check_mode=True).run()
        self.assertFalse(result['submitted'])
        self.assertEqual(result['actions'], ['delete'])

    def test_uncertain_creation_does_not_replay(self):
        self.client.request.side_effect = [{'template': []}, ManifoldError('lost response', status=-1)]
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(name='example'), 'template').run()
        self.assertTrue(caught.exception.result['changed'])
        self.assertTrue(caught.exception.result['outcome_unknown'])
        self.assertEqual(self.client.request.call_count, 2)

    def test_timeout_and_permission_error_after_accepted_update_retain_context(self):
        before = record('template')
        self.client.request.side_effect = self.reads('template', before) + [{}] + [ManifoldError('forbidden', status=403)]
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(resource_id=3, attributes={'CUSTOM': 'new'}), 'template').run()
        self.assertTrue(caught.exception.result['submitted'])
        self.assertEqual(caught.exception.result['actions'], ['update'])
        self.client.request.side_effect = self.reads('template', before) + [{}] + self.reads('template', *([before] * 8))
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(resource_id=3, attributes={'CUSTOM': 'new'}), 'template').run()
        self.assertIn('Timed out', str(caught.exception))
        self.assertTrue(caught.exception.result['changed'])

    def test_password_is_write_only_and_rotation_is_explicit(self):
        self.client.request.side_effect = self.reads('user', record('user'))
        result = ResourceOperation(self.client, self.p(resource_id=3, target_password='secret'), 'user').run()
        self.assertFalse(result['changed'])
        self.client.request.side_effect = self.reads('user', record('user')) + [{}] + self.reads('user', record('user'))
        result = ResourceOperation(self.client, self.p(resource_id=3, target_password='secret', update_password='always'), 'user').run()
        self.assertEqual(result['actions'], ['password'])
        self.assertFalse(result['completed'])
        self.assertNotIn('secret', str(result))
        with self.assertRaises(ManifoldError):
            ResourceOperation(self.client, self.p(resource_id=3, update_password='always'), 'user')

    def test_security_group_commit_and_propagation_failure(self):
        self.client.request.side_effect = self.reads('security_group', record('security_group')) + [{}, {}] + self.reads(
            'security_group', record('security_group', template={'values': {'CUSTOM': 'new'}}, error_instances=[7]))
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(resource_id=3, attributes={'CUSTOM': 'new'}, commit=True), 'security_group').run()
        self.assertEqual(caught.exception.result['actions'], ['update', 'commit'])
        self.assertEqual(self.client.request.call_args_list[2].args[0], '/v2/cloud/security-group/3/commit')

    def test_disk_attach_resize_and_detach(self):
        empty = parent()
        attached = parent()
        attached['template']['disk'] = [{'disk_id': 0, 'target': 'vdb', 'image_id': 2, 'size': 1024}]
        self.client.vms.side_effect = [[empty], [attached]]
        self.client.request.return_value = {'instance': 7}
        result = ChildOperation(self.client, self.p(vm_id=7, target='vdb', image_id=2, size=1024), 'vm_disk').run()
        self.assertEqual(result['resource_id'], 0)
        self.assertEqual(self.client.request.call_args.args[0], '/v2/cloud/instance/7/disk')
        self.assertEqual(self.client.request.call_args.kwargs['body'], {'disk': 'IMAGE_ID = "2"\nSIZE = "1024"\nTARGET = "vdb"'})
        larger = copy.deepcopy(attached)
        larger['template']['disk'][0]['size'] = 2048
        self.client.vms.side_effect = [[attached], [larger]]
        result = ChildOperation(self.client, self.p(vm_id=7, item_id=0, size=2048), 'vm_disk').run()
        self.assertEqual(result['actions'], ['resize'])
        self.assertEqual(self.client.request.call_args.kwargs['body'], {'size': 2048})
        self.client.vms.side_effect = [[larger], [empty]]
        result = ChildOperation(self.client, self.p(vm_id=7, item_id=0, state='absent'), 'vm_disk').run()
        self.assertEqual(result['actions'], ['detach'])

    def test_disk_shrink_and_identity_change_are_rejected(self):
        record_vm = parent()
        record_vm['template']['disk'] = [{'disk_id': 0, 'target': 'vdb', 'image_id': 2, 'size': 1024}]
        for fields in ({'size': 512}, {'image_id': 3}):
            self.client.vms.return_value = [record_vm]
            with self.subTest(fields=fields), self.assertRaises(OperationError):
                ChildOperation(self.client, self.p(vm_id=7, item_id=0, **fields), 'vm_disk').run()
        self.client.request.assert_not_called()

    def test_nic_stable_mac_and_network_immutability(self):
        attached = parent()
        attached['template']['nic'] = [{'id': 0, 'mac': '02:00:00:00:00:01', 'network_id': 4}]
        self.client.vms.side_effect = [[parent()], [attached]]
        result = ChildOperation(self.client, self.p(vm_id=7, mac='02:00:00:00:00:01', network_id=4), 'vm_nic').run()
        self.assertEqual(result['resource_id'], 0)
        self.assertEqual(self.client.request.call_args.kwargs['body'], {'nic': 'MAC = "02:00:00:00:00:01"\nNETWORK_ID = "4"'})
        self.client.reset_mock()
        self.client.vms.side_effect = [[attached]]
        result = ChildOperation(self.client, self.p(vm_id=7, mac='02:00:00:00:00:01', network_id=4), 'vm_nic').run()
        self.assertFalse(result['changed'])
        self.client.vms.side_effect = [[attached]]
        with self.assertRaises(OperationError):
            ChildOperation(self.client, self.p(vm_id=7, item_id=0, network_id=9), 'vm_nic').run()
        self.client.request.assert_not_called()

    def test_nic_security_groups_are_additive_and_sent_on_attach(self):
        attached = parent()
        attached['template']['nic'] = [{'id': 0, 'mac': '02:00:00:00:00:01', 'network_id': 4, 'security_groups': '0'}]
        both = parent()
        both['template']['nic'] = [{'id': 0, 'mac': '02:00:00:00:00:01', 'network_id': 4, 'security_groups': '0,12'}]
        self.client.vms.side_effect = [[attached], [attached], [both]]
        result = ChildOperation(self.client, self.p(vm_id=7, item_id=0, security_groups=[0, 12]), 'vm_nic').run()
        self.assertEqual(result['actions'], ['security_group'])
        call = self.client.request.call_args
        self.assertEqual((call.args[0], call.kwargs['method']), ('/v2/cloud/instance/7/nic/0/security-group/12', 'POST'))
        self.client.reset_mock()
        self.client.vms.side_effect = [[both]]
        self.assertFalse(ChildOperation(self.client, self.p(vm_id=7, item_id=0, security_groups=[12]), 'vm_nic').run()['changed'])
        self.client.request.assert_not_called()
        self.client.vms.side_effect = [[parent()], [attached]]
        ChildOperation(self.client, self.p(vm_id=7, mac='02:00:00:00:00:01', network_id=4, security_groups=[0]), 'vm_nic').run()
        self.assertEqual(self.client.request.call_args.kwargs['body'],
                         {'nic': 'MAC = "02:00:00:00:00:01"\nNETWORK_ID = "4"\nSECURITY_GROUPS = "0"'})
        with self.assertRaises(ManifoldError):
            ChildOperation(self.client, self.p(vm_id=7, item_id=0, security_groups=[-1]), 'vm_nic')
        # Group 1 must not match group 12.
        self.client.reset_mock()
        self.client.vms.side_effect = [[both]]
        prediction = ChildOperation(self.client, self.p(vm_id=7, item_id=0, security_groups=[1]), 'vm_nic', check_mode=True).run()
        self.assertEqual(prediction['actions'], ['security_group'])
        self.client.request.assert_not_called()

    def test_snapshot_and_disk_snapshot_create_restore_delete(self):
        for kind in ('vm_snapshot', 'vm_disk_snapshot'):
            empty, attached = parent(), parent()
            extras = {}
            if kind == 'vm_snapshot':
                attached['template']['snapshot'] = [{'snapshot_id': 0, 'name': 'backup'}]
                body, route = {'snapshot': 'backup'}, '/v2/cloud/instance/7/snapshot'
            else:
                extras = {'disk_id': 0}
                for item in (empty, attached):
                    item['template']['disk'] = [{'disk_id': 0}]
                    item['snapshots'] = []
                attached['snapshots'] = [{'disk_id': 0, 'snapshot': [{'id': 0, 'name': 'backup'}]}]
                body, route = {'description': 'backup'}, '/v2/cloud/instance/7/disk/0/snapshot'
            self.client.vms.side_effect = [[empty], [attached]]
            result = ChildOperation(self.client, self.p(vm_id=7, name='backup', **extras), kind).run()
            self.assertTrue(result['completed'])
            self.assertEqual(self.client.request.call_args.args[0], route)
            self.assertEqual(self.client.request.call_args.kwargs['body'], body)
            self.client.vms.side_effect = [[attached]]
            params = self.p(vm_id=7, item_id=0, state='restored', **extras)
            params['wait'] = False
            result = ChildOperation(self.client, params, kind).run()
            self.assertFalse(result['completed'])
            self.assertEqual(self.client.request.call_args.args[0], route + '/0/revert')
            with self.assertRaises(ManifoldError):
                ChildOperation(self.client, self.p(vm_id=7, item_id=0, state='restored', **extras), kind)
            self.client.vms.side_effect = [[attached], [empty]]
            result = ChildOperation(self.client, self.p(vm_id=7, item_id=0, state='absent', **extras), kind).run()
            self.assertTrue(result['completed'])
            self.assertEqual(self.client.request.call_args.kwargs['method'], 'DELETE')

    def test_schedule_absolute_time_idempotency_and_update(self):
        empty, attached = parent(), parent()
        attached['template']['sched_action'] = [{'id': '0', 'action': 'poweroff', 'time': '2000000000', 'repeat': '0'}]
        self.client.vms.side_effect = [[empty], [attached]]
        result = ChildOperation(self.client, self.p(vm_id=7, action='poweroff', time=2000000000), 'vm_schedule').run()
        self.assertEqual(result['resource_id'], 0)
        self.assertEqual(self.client.request.call_args.kwargs['body'], {'template': 'SCHED_ACTION = [ ACTION = "poweroff", TIME = "2000000000" ]'})
        self.client.reset_mock()
        self.client.vms.side_effect = [[attached]]
        result = ChildOperation(self.client, self.p(vm_id=7, action='poweroff', time=2000000000), 'vm_schedule').run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()

    def test_children_check_mode_unknown_states_and_missing_parents(self):
        self.client.vms.return_value = [parent()]
        result = ChildOperation(self.client, self.p(vm_id=7, target='vdb', size=100), 'vm_disk', check_mode=True).run()
        self.assertTrue(result['changed'])
        self.client.request.assert_not_called()
        self.client.vms.return_value = [dict(id=7, state='active', lcm_state='boot_failure')]
        with self.assertRaises(OperationError):
            ChildOperation(self.client, self.p(vm_id=7, target='vdb', size=100), 'vm_disk').run()
        self.client.vms.side_effect = ManifoldError('missing', status=404)
        result = ChildOperation(self.client, self.p(vm_id=7, item_id=0, state='absent'), 'vm_disk').run()
        self.assertFalse(result['changed'])

    def test_owner_permissions_and_marketplace_routes(self):
        before = record('template', permissions={'owner': {'use': False}})
        after = record('template', user_id=9, permissions={'owner': {'use': True}})
        self.client.request.side_effect = self.reads('template', before) + [{}] + self.reads('template', after)
        result = AdminOperation(self.client, self.p(resource_type='template', resource_id=3, owner_id=9), 'ownership').run()
        self.assertEqual(self.client.request.call_args_list[1].kwargs['body'], {'user': 9})
        self.assertTrue(result['completed'])
        self.client.reset_mock()
        self.client.request.side_effect = self.reads('marketplace_app', before) + [{}] + self.reads('marketplace_app', after)
        result = AdminOperation(self.client, self.p(resource_type='marketplace_app', resource_id=3, permissions={'owner_use': True}), 'permissions').run()
        self.assertEqual(self.client.request.call_args_list[1].args[0], '/v2/cloud/market/app/3/permissions')

    def test_quota_merges_omitted_limits_and_ignores_usage_counters(self):
        before = record('user', instance_quota={'instances': 10, 'cpu': 4, 'memory': 1024, 'cpu_used': 2})
        after = record('user', instance_quota={'instances': 20, 'cpu': 4, 'memory': 1024, 'cpu_used': 3})
        self.client.request.side_effect = self.reads('user', before) + [{}] + self.reads('user', after)
        result = AdminOperation(self.client, self.p(resource_type='user', resource_id=3, instance_quota={'instances': 20}), 'quota').run()
        body = self.client.request.call_args_list[1].kwargs['body']['template']
        self.assertIn('VMS = "20"', body)
        self.assertIn('MEMORY = "1024"', body)
        self.assertNotIn('CPU_USED', body)
        self.assertTrue(result['completed'])
        self.client.request.side_effect = self.reads('user', before)
        with self.assertRaises(OperationError):
            AdminOperation(self.client, self.p(resource_type='user', resource_id=3, instance_quota={'cpu_used': 1}), 'quota').run()

    def test_quota_never_turns_an_unset_vm_quota_into_zero_limits(self):
        for limits, expected in ((dict(cpu=0, memory=0, instances=0), 'VM = [ VMS = "20" ]'), (None, 'VM = [ VMS = "20" ]'),
                                 (dict(cpu=0, memory=1024, instances=5), 'VM = [ CPU = "0", MEMORY = "1024", VMS = "20" ]')):
            with self.subTest(limits=limits):
                self.client.request.reset_mock()
                after = record('user', instance_quota=dict(limits or {}, instances=20))
                self.client.request.side_effect = self.reads('user', record('user', instance_quota=limits)) + [{}] + self.reads('user', after)
                AdminOperation(self.client, self.p(resource_type='user', resource_id=3, instance_quota={'instances': 20}), 'quota').run()
                self.assertEqual(self.client.request.call_args_list[1].kwargs['body'], {'template': expected})

    def test_host_numeric_state_requires_mapping_and_does_not_evict(self):
        self.client.request.side_effect = self.reads('host', record('host', state=2))
        with self.assertRaises(OperationError):
            AdminOperation(self.client, self.p(host_id=3, status='disabled'), 'host').run()
        self.client.request.side_effect = self.reads('host', record('host', state=2)) + [{}] + self.reads('host', record('host', state=4))
        result = AdminOperation(self.client, self.p(host_id=3, status='disabled', expected_state='4'), 'host').run()
        self.assertEqual(result['actions'], ['host_status'])
        self.assertEqual(self.client.request.call_args_list[-2].kwargs['body'], {'status': 'disabled'})
        self.assertEqual(self.client.request.call_args_list[-2].kwargs['method'], 'POST')

    def test_migration_uses_verified_history_and_validates_target_host(self):
        before, after = parent(), parent()
        before['history_records'] = [{'sequence_number': 0, 'host_id': 1}]
        after['history_records'] = [{'sequence_number': 0, 'host_id': 1}, {'sequence_number': 1, 'host_id': 2}]
        self.client.vms.side_effect = [[before], [before], [after]]
        self.client.request.side_effect = [{'host': {'id': 2}}, {}]
        result = AdminOperation(self.client, self.p(vm_id=7, host_id=2), 'vm_migrate').run()
        self.assertTrue(result['completed'])
        self.assertEqual(self.client.request.call_args.args[0], '/v2/cloud/instance/7/move')
        self.assertEqual(self.client.request.call_args.kwargs['body'], {'host': 2, 'live_migrate': True, 'enforce_capacity': True, 'migration_type': 'save'})
        self.client.reset_mock()
        self.client.vms.side_effect = [[after], [after]]
        result = AdminOperation(self.client, self.p(vm_id=7, host_id=2), 'vm_migrate').run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()

    def test_membership_preserves_primary_and_adds_secondary_group(self):
        before = record('user', groups=[2], group_id=2)
        after = record('user', groups=[2, 9], group_id=2)
        self.client.request.side_effect = self.reads('user', before) + [{}] + self.reads('user', after)
        result = AdminOperation(self.client, self.p(user_id=3, group_id=9), 'user_group').run()
        self.assertEqual(result['actions'], ['add_group'])
        self.assertEqual(self.client.request.call_args_list[-2].args[0], '/v2/cloud/user/3/group/9')
        self.client.request.side_effect = self.reads('user', before)
        with self.assertRaises(OperationError):
            AdminOperation(self.client, self.p(user_id=3, group_id=2, state='absent'), 'user_group').run()

    def test_acl_tuple_idempotency_create_and_delete(self):
        entry = dict(id=0, user=4294967297, resource=8589934593, rights=1, zone=0)
        params = self.p(user=entry['user'], resource=entry['resource'], rights=1, zone=0)
        self.client.request.side_effect = [{'acls': []}, {'acl': 0}, {'acls': [entry]}]
        result = ACLOperation(self.client, params).run()
        self.assertEqual(result['resource_id'], 0)
        self.assertEqual(self.client.request.call_args_list[1].kwargs['body'], {key: value for key, value in entry.items() if key != 'id'})
        self.client.request.side_effect = [{'acls': [entry]}]
        result = ACLOperation(self.client, params).run()
        self.assertFalse(result['changed'])
        params['state'] = 'absent'
        self.client.request.side_effect = [{'acls': [entry]}, {}, {'acls': []}]
        self.assertTrue(ACLOperation(self.client, params).run()['completed'])

    def test_user_info_recursively_removes_known_secret_fields(self):
        user = dict(name='admin', password='hash', login_token=[{'token': 'secret'}],
                    template={'token_password': 'secret', 'values': {'RADOS_GW_SECRET_KEY': 'secret', 'CUSTOM': 'visible'}},
                    template_text='unfiltered secrets')
        cleaned = safe_user(user)
        self.assertNotIn('secret', str(cleaned))
        self.assertNotIn('password', cleaned)
        self.assertEqual(cleaned['template']['values'], {'CUSTOM': 'visible'})
        self.assertIn('password', user)  # Discovery does not mutate shared input.

    def test_renamed_lookup_fails_before_mutating_the_wrong_identity(self):
        self.client.request.side_effect = [{'template': [record('template')]}, {'template': record('template', name='renamed')}]
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(name='example'), 'template').run()
        self.assertFalse(caught.exception.result['changed'])
        self.assertEqual(self.client.request.call_count, 2)

    def test_existing_nic_mac_change_fails_instead_of_being_ignored(self):
        vm = parent(nic=[dict(id=0, mac='02:00:00:00:00:01', network_id=4)])
        self.client.vms.return_value = [vm]
        with self.assertRaises(OperationError):
            ChildOperation(self.client, self.p(vm_id=7, item_id=0, mac='02:00:00:00:00:02'), 'vm_nic').run()
        self.client.request.assert_not_called()

    def test_image_does_not_accept_an_unverified_persistence_encoding(self):
        self.client.request.side_effect = self.reads('image', record('image', persistent=0)) + [{}] + self.reads('image', record('image', persistent='0'))
        with self.assertRaises(OperationError) as caught:
            ResourceOperation(self.client, self.p(resource_id=3, persistent=True), 'image').run()
        self.assertEqual(caught.exception.result['actions'], ['persistent'])
        self.assertFalse(caught.exception.result['completed'])

    def test_pending_security_group_propagation_is_observed_without_recommit(self):
        pending = record('security_group', outdated_instances=[7])
        self.client.request.side_effect = self.reads('security_group', pending, record('security_group'))
        result = ResourceOperation(self.client, self.p(resource_id=3, commit=True), 'security_group').run()
        self.assertFalse(result['changed'])
        self.assertTrue(result['completed'])
        self.assertTrue(all('method' not in call.kwargs for call in self.client.request.call_args_list))

    def test_snapshot_names_are_case_sensitive(self):
        vm = parent(snapshot=[dict(snapshot_id=0, name='Backup')])
        self.client.vms.return_value = [vm]
        result = ChildOperation(self.client, self.p(vm_id=7, name='backup', state='absent'), 'vm_snapshot').run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()

    def test_security_group_permission_envelope_is_perms(self):
        before = record('security_group', permissions={'owner': {'use': False}})
        after = record('security_group', permissions={'owner': {'use': True}})
        self.client.request.side_effect = self.reads('security_group', before) + [{}] + self.reads('security_group', after)
        result = AdminOperation(self.client, self.p(resource_type='security_group', resource_id=3, permissions={'owner_use': True}), 'permissions').run()
        self.assertTrue(result['completed'])
        self.assertEqual(self.client.request.call_args_list[1].kwargs['body'], {'perms': {'owner_use': True}})

    def test_nil_resource_lists_are_empty_but_missing_envelopes_fail(self):
        for kind, (single, plural) in RESOURCE_KEYS.items():
            self.client.request.return_value = {plural: None}
            self.assertEqual(resource_records(self.client, kind), [])
            self.client.request.return_value = {}
            with self.assertRaises(ManifoldError):
                resource_records(self.client, kind)

    def test_first_quota_record_handles_a_nil_quota_slice(self):
        for kind, limit in (('network', {'leases': 4}), ('datastore', {'size': 1024}), ('image', {'running_instances': 2})):
            before = record('user', **{kind + '_quota': None})
            after = record('user', **{kind + '_quota': [dict(id='0', **limit)]})
            self.client.request.side_effect = self.reads('user', before) + [{}] + self.reads('user', after)
            result = AdminOperation(self.client, self.p(resource_type='user', resource_id=3, **{kind + '_quota': [dict(id=0, **limit)]}), 'quota').run()
            self.assertTrue(result['completed'])
