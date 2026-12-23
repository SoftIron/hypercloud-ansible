"""Provisioning lifecycle contracts without a live HyperCloud deployment."""
import copy
import json
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.provision import ProvisionError, VMOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.reconcile import render


def vm(identifier=7, name='app', state='off', lcm='init', memory=1024, metadata=None, persistent=True):
    return dict(id=identifier, name=name, state=state, lcm_state=lcm, user_id=1, group_id=2,
                template=dict(template_id=42, cpu=1.0, vcpu=1, memory=memory,
                              disk=[dict(persistent=persistent)], context=dict(values={})),
                user_template=dict(values=metadata or {}))


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ProvisionTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.clock = Clock()
        timer = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time', self.clock)
        timer.start()
        self.addCleanup(timer.stop)
        self.client.request.return_value = {'instance': 7}

    def operation(self, **params):
        defaults = dict(state='present', name='app', vm_id=None, wait=True, wait_timeout=6, poll_interval=1)
        defaults.update(params)
        return VMOperation(self.client, defaults)

    def existing(self, *records):
        first = records[0]
        self.client.vms.side_effect = [[first]] + [[record] if isinstance(record, dict) else record for record in records]

    def test_create_inherits_template_and_waits_through_initial_404(self):
        created = vm()
        self.client.vms.side_effect = [[], ManifoldError('not yet visible', status=404), [created]]
        self.client.request.side_effect = [{'template': {'id': 42}}, {'template': 7}]
        result = self.operation(template_id=42, memory=1024).run()
        self.assertTrue(result['changed'])
        self.assertTrue(result['completed'])
        self.assertEqual(result['vm_id'], 7)
        call = self.client.request.call_args
        self.assertEqual(call.args[0], '/v2/cloud/template/42/instantiate')
        self.assertEqual(call.kwargs['method'], 'PATCH')
        self.assertEqual(call.kwargs['body'], dict(name='app', data='MEMORY = "1024"', hold=False, disk_copy=False))

    def test_create_with_nics_security_groups_and_disk_sizes(self):
        created = vm()
        self.client.vms.side_effect = [[], [created]]
        self.client.request.side_effect = [{'template': {'id': 42}}, {'instance': 7}]
        nics = [dict(network_id=5, security_groups=[0, 12, 0], ip='10.0.0.5', mac=None, model='virtio', method='static')]
        disks = [dict(image_id=17, size=51200, target='vda', persistent=None), dict(image_id=None, size=102400, target='vdb', persistent=None)]
        self.operation(template_id=42, memory=1024, nics=nics, disks=disks).run()
        data = self.client.request.call_args.kwargs['body']['data']
        self.assertIn('MEMORY = "1024"', data)
        self.assertIn('NIC = [ IP = "10.0.0.5", METHOD = "static", MODEL = "virtio", NETWORK_ID = "5", SECURITY_GROUPS = "0,12" ]', data)
        self.assertIn('DISK = [ IMAGE_ID = "17", SIZE = "51200", TARGET = "vda" ]', data)
        self.assertIn('DISK = [ SIZE = "102400", TARGET = "vdb" ]', data)

    def test_create_in_vm_group_and_validation(self):
        self.client.vms.side_effect = [[], [vm()]]
        self.client.request.side_effect = [{'template': {'id': 42}}, {'instance': 7}]
        self.operation(template_id=42, vm_group=dict(group_id=9, role='web')).run()
        self.assertIn('VMGROUP = [ ROLE = "web", VMGROUP_ID = "9" ]', self.client.request.call_args.kwargs['body']['data'])
        with self.assertRaises(ManifoldError):
            self.operation(template_id=42, vm_group=dict(group_id=-1))

    def test_reconcile_children_attaches_adds_groups_and_grows_disks(self):
        record = vm(state='active', lcm='running')
        record['template']['nic'] = [dict(nic_id=0, network_id=5, security_groups='0')]
        record['template']['disk'] = [dict(disk_id=0, target='vda', size=1000, persistent=True)]
        grown = copy.deepcopy(record)
        grown['template']['nic'] = [dict(nic_id=0, network_id=5, security_groups='0,12'), dict(nic_id=1, network_id=6)]
        grown['template']['disk'] = [dict(disk_id=0, target='vda', size=2000, persistent=True), dict(disk_id=1, target='vdb', size=500, persistent=True)]
        self.client.vms.side_effect = [[record], [record], [grown], [grown]]
        result = self.operation(
            reconcile_children=True,
            nics=[dict(network_id=5, security_groups=[0, 12]), dict(network_id=6)],
            disks=[dict(target='vda', size=2000), dict(target='vdb', size=500)]).run()
        self.assertEqual(sorted(result['actions']), ['disk_attach', 'disk_resize', 'nic_attach', 'nic_security_group'])
        calls = {(c.kwargs['method'], c.args[0]) for c in self.client.request.call_args_list}
        self.assertIn(('POST', '/v2/cloud/instance/7/nic/0/security-group/12'), calls)
        self.assertIn(('POST', '/v2/cloud/instance/7/nic'), calls)
        self.assertIn(('POST', '/v2/cloud/instance/7/disk'), calls)
        self.assertIn(('PATCH', '/v2/cloud/instance/7/disk/0/size'), calls)
        self.assertTrue(result['completed'])

    def test_reconcile_children_is_idempotent_and_never_destroys(self):
        record = vm()
        record['template']['nic'] = [dict(nic_id=0, network_id=5, security_groups='0,12'), dict(nic_id=1, network_id=9)]
        record['template']['disk'] = [dict(disk_id=0, target='vda', size=2000, persistent=True)]
        self.existing(record)
        result = self.operation(reconcile_children=True, nics=[dict(network_id=5, security_groups=[12])],
                                disks=[dict(target='vda', size=2000)]).run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()
        for kwargs in (dict(disks=[dict(target='vda', size=10)]), dict(disks=[dict(size=10)]),
                       dict(nics=[dict(network_id=5, ip='10.9.9.9')]), dict(disks=[dict(target='vda', image_id=3)])):
            record['template']['nic'][0]['ip'] = '10.0.0.1'
            record['template']['disk'][0]['image_id'] = 4
            self.existing(record)
            with self.assertRaises(ProvisionError):
                self.operation(reconcile_children=True, **kwargs).run()
        self.client.request.assert_not_called()

    def test_invalid_nics_and_disks_are_rejected(self):
        for params in (dict(nics=[dict(network_id=-1)]), dict(nics=[dict(network_id=1, security_groups=[-2])]),
                       dict(disks=[dict(target='vda')]), dict(disks=[dict(size=0)]),
                       dict(state='absent', disks=[dict(size=10)])):
            with self.assertRaises(ManifoldError):
                self.operation(template_id=42, **params)

    def test_existing_vm_children_match_or_fail(self):
        record = vm()
        record['template']['nic'] = [dict(network_id=5, security_groups='12,0')]
        record['template']['disk'] = [dict(persistent=True, size=51200)]
        self.existing(record)
        result = self.operation(template_id=42, nics=[dict(network_id=5, security_groups=[0, 12])], disks=[dict(size=51200)]).run()
        self.assertFalse(result['changed'])
        self.existing(record)
        with self.assertRaises(ProvisionError):
            self.operation(template_id=42, disks=[dict(size=999)]).run()
        self.existing(record)
        with self.assertRaises(ProvisionError):
            self.operation(template_id=42, nics=[dict(network_id=5), dict(network_id=6)]).run()

    def test_unchanged_second_run_has_no_mutations(self):
        self.existing(vm())
        result = self.operation(template_id=42, cpu=1.0, memory=1024).run()
        self.assertFalse(result['changed'])
        self.assertTrue(result['completed'])
        self.client.request.assert_not_called()

    def test_offline_resize_preserves_unmanaged_fields_and_verifies_result(self):
        self.existing(vm(), vm(memory=2048))
        result = self.operation(memory=2048).run()
        self.assertEqual(result['actions'], ['resize'])
        body = self.client.request.call_args.kwargs['body']
        self.assertEqual(body, dict(template='MEMORY = "2048"', enforce_capacity=True))
        self.assertEqual(result['vm']['template']['memory'], 2048)

    def test_running_resize_requires_explicit_opt_in_before_any_mutations(self):
        self.existing(vm(state='active', lcm='running'))
        with self.assertRaises(ProvisionError) as caught:
            self.operation(memory=2048, metadata={'ENV': 'new'}).run()
        self.assertIn('allow_shutdown', str(caught.exception))
        self.assertFalse(caught.exception.result['changed'])
        self.client.request.assert_not_called()

    def test_running_resize_powers_off_and_restores_running(self):
        running = vm(state='active', lcm='running')
        self.existing(running, vm(), vm(memory=2048), vm(state='active', lcm='running', memory=2048))
        result = self.operation(memory=2048, allow_shutdown=True).run()
        self.assertEqual(result['actions'], ['poweroff', 'resize', 'resume'])
        self.assertEqual(result['vm']['state'], 'active')
        self.assertTrue(result['completed'])

    def test_partial_update_failure_keeps_completed_actions_and_changed(self):
        self.existing(vm())
        self.client.request.side_effect = [{'instance': 7}, ManifoldError('rename denied', status=403)]
        with self.assertRaises(ProvisionError) as caught:
            self.operation(vm_id=7, name='renamed', memory=2048).run()
        result = caught.exception.result
        self.assertTrue(result['changed'])
        self.assertTrue(result['submitted'])
        self.assertEqual(result['actions'], ['resize'])
        self.assertEqual(result['pending_action'], 'rename')

    def test_metadata_merge_and_redacted_diff_preserve_unmanaged_attributes(self):
        old = vm(metadata={'ENV': 'old', 'UNMANAGED': 'keep'})
        new = vm(metadata={'ENV': 'new-secret', 'UNMANAGED': 'keep'})
        self.existing(old, new)
        operation = self.operation(metadata={'ENV': 'new-secret'})
        operation.show_diff = True
        result = operation.run()
        self.assertEqual(self.client.request.call_args.kwargs['body'], dict(template='ENV = "new-secret"', merge=True))
        self.assertNotIn('new-secret', json.dumps(result))
        self.assertNotIn('UNMANAGED', json.dumps(result))
        self.assertEqual(result['diff']['after']['metadata']['ENV'], '[REDACTED: changed]')

    def test_name_collision_fails_before_any_mutation(self):
        self.client.vms.return_value = [vm(), vm(identifier=8)]
        with self.assertRaises(ProvisionError):
            self.operation(template_id=42).run()
        self.client.request.assert_not_called()

    def test_owner_scope_selects_one_vm_and_rejects_wrong_explicit_id(self):
        first, other = vm(), vm(identifier=8)
        other['user_id'] = 99
        self.client.vms.side_effect = [[first, other], [first]]
        result = self.operation(user_id=1, group_id=2).run()
        self.assertEqual(result['vm_id'], 7)
        self.client.vms.side_effect = [[other]]
        with self.assertRaises(ProvisionError):
            self.operation(vm_id=8, user_id=1).run()
        self.client.request.assert_not_called()

    def test_scoped_missing_name_does_not_create_under_wrong_owner(self):
        self.client.vms.return_value = []
        with self.assertRaises(ProvisionError):
            self.operation(template_id=42, user_id=99).run()
        self.client.request.assert_not_called()

    def test_missing_explicit_id_does_not_create(self):
        self.client.vms.side_effect = ManifoldError('missing', status=404)
        with self.assertRaises(ProvisionError):
            self.operation(vm_id=0, template_id=42).run()
        self.client.request.assert_not_called()

    def test_source_template_change_and_context_change_do_not_recreate(self):
        # The stored context carries the previous values: keys the platform dropped
        # (e.g. NETWORK) pass as "unverifiable", so drift must be tested with keys
        # that are actually stored.
        for params in ({'template_id': 99}, {'context': {'CUSTOM': 'changed'}}, {'user_data': 'echo changed'}):
            stored = vm()
            stored['template']['context']['values'] = {'CUSTOM': 'original', 'START_SCRIPT_BASE64': 'b2xk'}
            self.existing(stored)
            with self.subTest(params=params), self.assertRaises(ProvisionError):
                self.operation(**params).run()
        self.client.request.assert_not_called()

    def test_creation_script_and_ssh_context_are_encoded_and_redacted(self):
        self.client.vms.return_value = []
        self.client.request.return_value = {'template': {'id': 42}}
        operation = self.operation(template_id=42, user_data='echo secret', ssh_public_key='ssh-ed25519 test')
        operation.check_mode = True
        operation.deadline = None
        operation.show_diff = True
        result = operation.run()
        self.assertNotIn('echo secret', json.dumps(result))
        self.assertNotIn('ssh-ed25519 test', json.dumps(result))
        self.assertIn('START_SCRIPT_BASE64', result['diff']['after']['context'])
        self.assertEqual(self.client.request.call_count, 1)
        self.assertFalse(result['submitted'])

    def test_same_creation_context_is_idempotent(self):
        record = vm()
        record['template']['context'] = dict(values={'CUSTOM': 'value'}, ssh_public_key='ssh-ed25519 test')
        self.existing(record)
        result = self.operation(context={'CUSTOM': 'value'}, ssh_public_key='ssh-ed25519 test').run()
        self.assertFalse(result['changed'])

    def test_template_injection_is_escaped_and_reserved_metadata_rejected(self):
        value = 'hello"\nCPU=999\n[broken]'
        self.assertEqual(render({'CUSTOM': value}), 'CUSTOM = ' + json.dumps(value))
        for mapping in ({'CPU': '9'}, {'DISK': 'bad'}, {1: 'bad'}, {'a': '1', 'A': '2'}, {'CUSTOM': {'nested': 'bad'}}):
            with self.subTest(mapping=mapping), self.assertRaises(ManifoldError):
                self.operation(metadata=mapping)

    def test_delete_persistent_disks_and_repeat_done_is_unchanged(self):
        self.existing(vm(), vm(state='done'))
        result = self.operation(state='absent').run()
        self.assertEqual(result['actions'], ['terminate'])
        self.assertIsNone(result['vm'])
        self.assertTrue(result['completed'])
        self.client.reset_mock()
        self.client.vms.side_effect = [[vm(state='done')]]
        result = self.operation(vm_id=7, state='absent').run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()

    def test_delete_missing_id_and_name_are_unchanged(self):
        self.client.vms.side_effect = ManifoldError('missing', status=404)
        result = self.operation(vm_id=7, state='absent').run()
        self.assertFalse(result['changed'])
        self.client.vms.side_effect = None
        self.client.vms.return_value = []
        result = self.operation(state='absent').run()
        self.assertFalse(result['changed'])
        self.client.request.assert_not_called()

    def test_nonpersistent_or_unknown_disks_require_explicit_discard(self):
        for record in (vm(persistent=False), vm(persistent='NO'), vm(persistent=None)):
            self.existing(record)
            with self.subTest(record=record), self.assertRaises(ProvisionError):
                self.operation(state='absent').run()
        self.client.request.assert_not_called()
        self.existing(vm(persistent=False), vm(state='done'))
        result = self.operation(state='absent', disk_policy='discard_nonpersistent', force=True).run()
        self.assertEqual(result['actions'], ['terminate-hard'])

    def test_failed_vm_requires_force_and_uses_delete_recovery(self):
        broken = vm(state='active', lcm='boot_failure')
        self.existing(broken)
        with self.assertRaisesRegex(ProvisionError, 'force: true'):
            self.operation(state='absent').run()
        self.client.request.assert_not_called()
        # The old state can remain visible until the platform starts the deletion.
        self.existing(broken, broken, vm(state='active', lcm='cleanup_delete'), vm(state='done'))
        result = self.operation(state='absent', force=True).run()
        self.assertEqual((result['actions'], result['completed']), (['recover_delete'], True))
        call, = self.client.request.call_args_list
        self.assertEqual((call.args[0], call.kwargs['body']), ('/v2/cloud/instance/7/recover', {'operation': 'delete'}))
        self.existing(vm(state='active', lcm='boot_failure', persistent=False))
        with self.assertRaisesRegex(ProvisionError, 'disk_policy'):
            self.operation(state='absent', force=True).run()

    def test_inflight_termination_is_not_replayed(self):
        self.existing(vm(state='active', lcm='cleanup_delete'), vm(state='done'))
        result = self.operation(state='absent').run()
        self.assertFalse(result['changed'])
        self.assertTrue(result['completed'])
        self.client.request.assert_not_called()

    def test_delete_404_after_acceptance_is_completed(self):
        self.existing(vm(), ManifoldError('missing', status=404))
        result = self.operation(state='absent').run()
        self.assertTrue(result['completed'])
        self.assertTrue(result['changed'])

    def test_creation_response_variants_verify_identity_and_reject_ambiguous_ids(self):
        for response in ({'instance': 7}, {'template': 7}, {'instance': 7, 'template': 7}):
            self.client.vms.side_effect = [[], [vm()]]
            self.client.request.side_effect = [{'template': {'id': 42}}, response]
            result = self.operation(template_id=42).run()
            self.assertEqual(result['vm_id'], 7)
        for response in ({}, {'instance': True}, {'instance': 7, 'template': 8}):
            self.client.vms.side_effect = [[]]
            self.client.request.side_effect = [{'template': {'id': 42}}, response]
            with self.subTest(response=response), self.assertRaises(ProvisionError) as caught:
                self.operation(template_id=42).run()
            self.assertTrue(caught.exception.result['submitted'])
            self.assertTrue(caught.exception.result['changed'])

    def test_creation_wrong_name_cannot_update_unrelated_vm(self):
        self.client.vms.side_effect = [[], [vm(name='unrelated')]]
        self.client.request.side_effect = [{'template': {'id': 42}}, {'instance': 7}]
        with self.assertRaises(ProvisionError) as caught:
            self.operation(template_id=42).run()
        self.assertIn('unexpected VM name', str(caught.exception))
        self.assertEqual(self.client.request.call_count, 2)

    def test_uncertain_creation_never_replays(self):
        self.client.vms.return_value = []
        self.client.request.side_effect = [{'template': {'id': 42}}, ManifoldError('lost response', status=-1)]
        with self.assertRaises(ProvisionError) as caught:
            self.operation(template_id=42).run()
        self.assertTrue(caught.exception.result['outcome_unknown'])
        self.assertTrue(caught.exception.result['changed'])
        self.assertEqual(self.client.request.call_count, 2)

    def test_timeout_after_resize_and_initial_permission_failure(self):
        old = vm()
        self.client.vms.side_effect = None
        self.client.vms.return_value = [old]
        with self.assertRaises(ProvisionError) as caught:
            self.operation(memory=2048, wait_timeout=2).run()
        self.assertTrue(caught.exception.result['changed'])
        self.assertEqual(caught.exception.result['actions'], ['resize'])
        self.client.reset_mock()
        self.client.vms.side_effect = ManifoldError('forbidden', status=403)
        with self.assertRaises(ProvisionError) as caught:
            self.operation().run()
        self.assertFalse(caught.exception.result['changed'])
        self.client.request.assert_not_called()

    def test_check_mode_resize_and_delete_do_not_mutate(self):
        for params, action in (({'memory': 2048}, 'resize'), ({'state': 'absent'}, 'terminate')):
            self.existing(vm())
            operation = self.operation(**params)
            operation.check_mode = True
            operation.deadline = None
            result = operation.run()
            self.assertTrue(result['changed'])
            self.assertFalse(result['submitted'])
            self.assertFalse(result['completed'])
            self.assertEqual(result['actions'], [action])
        self.client.request.assert_not_called()

    def test_wait_false_is_submission_only_and_empty_metadata_is_unmanaged(self):
        self.existing(vm())
        result = self.operation(memory=2048, wait=False).run()
        self.assertTrue(result['submitted'])
        self.assertFalse(result['completed'])
        self.assertEqual(self.client.vms.call_count, 2)
        self.existing(vm(metadata={'ENV': 'keep'}))
        result = self.operation(metadata={}).run()
        self.assertFalse(result['changed'])

    def test_invalid_inputs_and_malformed_template_fail_cleanly(self):
        for params in ({'cpu': float('nan')}, {'vcpu': 0}, {'memory': -1}, {'name': 'bad\nname'}, {'force': True}):
            with self.subTest(params=params), self.assertRaises(ManifoldError):
                self.operation(**params)
        record = vm()
        record['template'] = []
        self.existing(record)
        with self.assertRaises(ProvisionError):
            self.operation(memory=2048).run()

    def test_redacted_summary_never_returns_raw_context_or_user_template(self):
        record = vm(metadata={'SECRET': 'password'})
        record['template']['context'] = {'values': {'SECRET': 'another-password'}}
        self.existing(copy.deepcopy(record))
        result = self.operation().run()
        self.assertNotIn('password', json.dumps(result))
        self.assertNotIn('context', result['vm']['template'])
