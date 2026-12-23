"""State reconciliation and failure reporting, with a simulated monotonic clock."""
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.power import PowerError, PowerOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import INSTANCE_STATES, LCM_STATES
from ansible_collections.hypercloud.ansible.plugins.modules import vm_power


class Result(Exception):
    def __init__(self, data):
        self.data = data


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def vm(state='active', lcm='running', identifier=7):
    return dict(id=identifier, state=state, lcm_state=lcm)


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.clock_patch = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time', self.clock)
        self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)
        self.client = Mock()
        self.client.request.return_value = {'instance': 7}

    def run_operation(self, records, **kwargs):
        self.client.vms.side_effect = [[record] if isinstance(record, dict) else record for record in records]
        return PowerOperation(self.client, 7, **kwargs).run()

    def test_contract_fixture_matches_pinned_public_enums(self):
        fixture = Path(__file__).resolve().parents[3] / 'fixtures/manifold_v2_contract.json'
        contract = json.loads(fixture.read_text())
        self.assertEqual(set(contract['instance_states']), INSTANCE_STATES)
        self.assertEqual(set(contract['lcm_states']), LCM_STATES)

    def test_already_satisfied_states_include_off_and_legacy_alias(self):
        for desired, actual, lcm in (('running', 'active', 'running'), ('poweredoff', 'off', 'init'),
                                     ('poweredoff', 'poweroff', 'init'), ('stopped', 'stopped', 'init')):
            with self.subTest(desired=desired, actual=actual):
                result = self.run_operation([vm(actual, lcm)], state=desired)
                self.assertFalse(result['changed'])
                self.assertTrue(result['completed'])
                self.assertFalse(result['submitted'])
        self.client.request.assert_not_called()

    def test_vm_id_zero_is_valid_for_power_operations(self):
        self.client.vms.side_effect = [[vm('off', 'init', identifier=0)], [vm(identifier=0)]]
        result = PowerOperation(self.client, 0, state='running').run()
        self.assertEqual(result['vm_id'], 0)
        self.assertTrue(result['completed'])
        self.assertEqual(self.client.request.call_args.args[0], '/v2/cloud/instance/0/action')

    def test_each_action_waits_for_final_state_and_returns_final_vm(self):
        for desired, before, target, action, force in (
            ('running', vm('off', 'init'), vm(), 'resume', False),
            ('poweredoff', vm(), vm('off', 'init'), 'poweroff', False),
            ('poweredoff', vm(), vm('off', 'init'), 'poweroff-hard', True),
            ('stopped', vm(), vm('stopped', 'init'), 'stop', False),
        ):
            with self.subTest(desired=desired, force=force):
                self.client.reset_mock()
                result = self.run_operation([before, vm('active', 'boot'), target], state=desired, force=force)
                self.assertEqual(result['vm'], target)
                self.assertTrue(result['completed'])
                self.assertTrue(result['submitted'])
                self.assertTrue(result['changed'])
                self.assertEqual(result['vm_observation'], 'final')
                self.assertEqual(self.client.request.call_count, 1)
                self.assertEqual(self.client.request.call_args.kwargs['body'], {'action': action})

    def test_existing_transition_reaching_target_does_not_mutate(self):
        result = self.run_operation([vm('active', 'boot'), vm()], state='running')
        self.assertFalse(result['changed'])
        self.assertTrue(result['completed'])
        self.client.request.assert_not_called()

    def test_existing_transition_settles_then_submits_once(self):
        result = self.run_operation([vm('active', 'shutdown_poweroff'), vm('off', 'init'), vm()], state='running')
        self.assertTrue(result['submitted'])
        self.assertEqual(self.client.request.call_count, 1)

    def test_failure_after_submission_reports_last_state_and_changed(self):
        with self.assertRaises(PowerError) as caught:
            self.run_operation([vm('off', 'init'), vm('active', 'boot_failure')], state='running')
        result = caught.exception.result
        self.assertTrue(result['changed'])
        self.assertTrue(result['submitted'])
        self.assertFalse(result['completed'])
        self.assertEqual(result['last_lcm_state'], 'boot_failure')
        self.assertEqual(result['vm_id'], 7)
        self.assertEqual(self.client.request.call_count, 1)

    def test_timeout_after_submission_and_before_submission(self):
        for records, submitted in (([vm('off', 'init')] + [vm('active', 'boot')] * 4, True),
                                   ([vm('active', 'boot')] * 4, False)):
            with self.subTest(submitted=submitted), self.assertRaises(PowerError) as caught:
                self.run_operation(records, state='running', wait_timeout=3, poll_interval=2)
            self.assertEqual(caught.exception.result['submitted'], submitted)
            self.assertEqual(caught.exception.result['changed'], submitted)
            self.assertIn('Timed out', str(caught.exception))

    def test_target_observed_after_deadline_does_not_report_completion(self):
        reads = [vm('off', 'init'), vm()]

        def read(*args, **kwargs):
            record = reads.pop(0)
            if not reads:
                self.clock.now = 4
            return [record]

        self.client.vms.side_effect = read
        with self.assertRaises(PowerError) as caught:
            PowerOperation(self.client, 7, state='running', wait_timeout=3).run()
        self.assertTrue(caught.exception.result['submitted'])
        self.assertTrue(caught.exception.result['changed'])
        self.assertFalse(caught.exception.result['completed'])
        self.assertIn('Timed out', str(caught.exception))

    def test_read_failure_after_accepted_action_keeps_mutation_context(self):
        with self.assertRaises(PowerError) as caught:
            self.run_operation([vm('off', 'init'), ManifoldError('read forbidden', status=403)], state='running')
        self.assertTrue(caught.exception.result['submitted'])
        self.assertTrue(caught.exception.result['changed'])
        self.assertEqual(caught.exception.result['status'], 403)
        self.assertEqual(caught.exception.result['last_state'], 'off')

    def test_ambiguous_action_failure_is_not_replayed(self):
        for error, accepted, unknown in ((ManifoldError('lost response', status=-1), False, True),
                                         (ManifoldError('server failure', status=500), False, True),
                                         (ManifoldError('bad JSON', changed=True), True, False),
                                         (ManifoldError('forbidden', status=403), False, False)):
            self.client.reset_mock()
            self.client.request.side_effect = error
            with self.subTest(error=str(error)), self.assertRaises(PowerError) as caught:
                self.run_operation([vm('off', 'init')], state='running')
            self.assertEqual(caught.exception.result['submitted'], accepted)
            self.assertEqual(caught.exception.result['outcome_unknown'], unknown)
            self.assertEqual(caught.exception.result['changed'], accepted or unknown)
            self.assertEqual(self.client.request.call_count, 1)

    def test_check_mode_predicts_without_polling_or_mutation(self):
        result = self.run_operation([vm('off', 'init')], state='running', check_mode=True)
        self.assertTrue(result['changed'])
        self.assertFalse(result['submitted'])
        self.assertFalse(result['completed'])
        self.assertEqual(result['action'], 'resume')
        self.assertEqual(self.clock.now, 0)
        self.client.request.assert_not_called()

    def test_wait_false_returns_pre_action_snapshot(self):
        initial = vm('off', 'init')
        result = self.run_operation([initial], state='running', wait=False)
        self.assertEqual(result['vm'], initial)
        self.assertEqual(result['vm_observation'], 'pre_action')
        self.assertTrue(result['submitted'])
        self.assertFalse(result['completed'])
        self.assertEqual(self.client.vms.call_count, 1)

    def test_reboot_requires_submission_only_and_always_changes(self):
        for force in (False, True):
            result = self.run_operation([vm()], state='rebooted', force=force, wait=False)
            self.assertTrue(result['changed'])
            self.assertFalse(result['completed'])
            self.assertEqual(result['action'], 'reboot-hard' if force else 'reboot')
        with self.assertRaises(ManifoldError):
            PowerOperation(self.client, 7, 'rebooted')

    def test_suspend_undeploy_and_release_of_held_vm(self):
        for before, state, force, action, after in (
                (vm(), 'suspended', False, 'suspend', vm('suspended', 'init')),
                (vm(), 'undeployed', False, 'undeploy', vm('undeployed', 'init')),
                (vm(), 'undeployed', True, 'undeploy-hard', vm('undeployed', 'init')),
                (vm('hold', 'init'), 'running', False, 'release', vm())):
            with self.subTest(state=state, force=force):
                result = self.run_operation([before, vm('pending', 'init'), after], state=state, force=force)
                self.assertEqual((result['action'], result['completed']), (action, True))
        for current in ('off', 'hold'):
            with self.assertRaises(PowerError):
                self.run_operation([vm(current, 'init')], state='suspended')

    def test_unsupported_failed_and_non_operable_states_never_mutate(self):
        for record in (vm(3, 3), vm('active', 'future_state'), vm('active', 'unknown'),
                       vm('done', 'init'), vm('cloning_failed', 'init'),
                       vm('off', 'init', identifier=8)):
            with self.subTest(record=record), self.assertRaises(PowerError):
                self.run_operation([record], state='running')
        self.client.request.assert_not_called()

    def test_transition_in_check_mode_or_without_wait_fails_without_mutating(self):
        for options in ({'check_mode': True}, {'wait': False}):
            with self.subTest(options=options), self.assertRaises(PowerError):
                self.run_operation([vm('active', 'boot')], state='running', **options)
        self.client.request.assert_not_called()

    def test_invalid_parameters_never_read_or_mutate(self):
        for options in ({'vm_id': -1}, {'force': True}, {'wait_timeout': 0},
                        {'poll_interval': float('nan')}, {'wait_timeout': float('inf')}):
            params = dict(vm_id=7, state='running', **{key: value for key, value in options.items() if key != 'vm_id'})
            params['vm_id'] = options.get('vm_id', 7)
            with self.subTest(options=options), self.assertRaises(ManifoldError):
                PowerOperation(self.client, **params)
        self.client.vms.assert_not_called()
        self.client.request.assert_not_called()

    def test_module_adapter_preserves_failure_details(self):
        module = Mock()
        module.params = dict(api_url='https://cloud.example.com', username=None, password=None, token='t',
                             validate_certs=True, timeout=30, vm_id=7, state='running', force=False,
                             wait=True, wait_timeout=3, poll_interval=2)
        module.check_mode = False

        def fail(**data):
            raise Result(data)

        module.fail_json.side_effect = fail
        failure = dict(changed=True, submitted=True, vm_id=7, last_state='active', last_lcm_state='boot_failure')
        with patch.object(vm_power, 'AnsibleModule', return_value=module), patch.object(vm_power, 'PowerOperation') as operation:
            operation.return_value.run.side_effect = PowerError('boot failed', failure)
            with self.assertRaises(Result) as caught:
                vm_power.main()
        self.assertEqual(caught.exception.data['last_lcm_state'], 'boot_failure')
        self.assertTrue(caught.exception.data['changed'])
