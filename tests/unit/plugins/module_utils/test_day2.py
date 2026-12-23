"""Day-2 operation routes, idempotency, and refusal contracts."""
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.administration import AdminOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.day2 import OPERATIONS
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import OperationError


class Clock:
    now = 0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def vm(state='active', lcm='running', host=None, **template):
    fields = dict(disk=[dict(disk_id=0)], nic=[dict(id=0, security_groups='0')])
    fields.update(template)
    history = [] if host is None else [dict(sequence_number=0, host_id=9), dict(sequence_number=1, host_id=host)]
    return dict(id=7, state=state, lcm_state=lcm, template=fields, history_records=history)


def network(*ranges):
    return {'network': dict(id=5, name='lan', arpool=list(ranges) or None)}


def address_range(**extra):
    return dict(dict(arid='0', type='IP4', ip='192.0.2.100', mac='02:00:c0:00:02:64', size=50, parent_network_arid='', leases=None), **extra)


def image(*snapshots):
    return {'image': dict(id=9, name='base', snapshots=dict(snapshot=[dict(id=item) for item in snapshots] or None))}


class Day2Tests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        timer = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time', Clock())
        timer.start()
        self.addCleanup(timer.stop)

    def run_day2(self, kind, vms=(), responses=(), check_mode=False, **params):
        self.client.reset_mock()
        self.client.vms.side_effect = [[item] for item in vms]
        self.client.request.side_effect = list(responses)
        options = dict(wait=True, wait_timeout=4, poll_interval=1)
        options.update(params)
        if kind in ('lock', 'permissions', 'ownership'):
            return AdminOperation(self.client, options, kind, check_mode).run()
        return OPERATIONS[kind](self.client, options, check_mode).run()

    def writes(self):
        return [(call.kwargs['method'], call.args[0].removeprefix('/v2/cloud/'), call.kwargs.get('body'))
                for call in self.client.request.call_args_list if call.kwargs.get('method', 'GET') != 'GET']

    def refuses(self, message, kind, **kwargs):
        with self.assertRaisesRegex(ManifoldError, message):
            self.run_day2(kind, **kwargs)
        self.assertEqual(self.writes(), [])

    def test_lock_routes_and_idempotency(self):
        for kind, key, path in (('template', 'template', 'template'), ('image', 'image', 'image'), ('network', 'network', 'network'),
                                ('router', 'router', 'router'), ('vm_group', 'instance_group', 'instance-group'),
                                ('marketplace_app', 'application', 'market/app')):
            with self.subTest(kind=kind):
                free, locked = ({key: dict(id=3, lock=dict(locked=value))} for value in (False, True))
                target = dict(resource_type=kind, resource_id=3)
                self.assertTrue(self.run_day2('lock', responses=[free, {}, locked], state='locked', level='admin', **target)['completed'])
                self.assertEqual(self.writes(), [('PATCH', path + '/3/lock', {'level': 'admin', 'test': False})])
                self.assertFalse(self.run_day2('lock', responses=[locked], state='locked', level='use', **target)['changed'])
                self.assertTrue(self.run_day2('lock', responses=[locked, {}, free], state='unlocked', **target)['completed'])
                self.assertEqual(self.writes(), [('PATCH', path + '/3/unlock', None)])

    def test_vm_group_records_with_go_field_names(self):
        def record(level=0, time=0, use=0, owner=0):
            return dict(ID=3, UID=owner, GID=0, Name='stack', Roles={'Role': []}, Lock=dict(Locked=level, Owner=0, Time=time, ReqID=1),
                        Permissions=dict(OwnerU=1, OwnerM=1, OwnerA=0, GroupU=use, GroupM=0, GroupA=0, OtherU=0, OtherM=0, OtherA=0))
        target = dict(resource_type='vm_group', resource_id=3)
        for locked in (record(level=2, time=1766512800), record(level=2), record(time=1766512800)):
            self.assertTrue(self.run_day2('lock', responses=[record(), {}, locked], state='locked', level='manage', **target)['completed'])
            self.assertFalse(self.run_day2('lock', responses=[locked], state='locked', level='manage', **target)['changed'])
            self.assertTrue(self.run_day2('lock', responses=[locked, {}, record()], state='unlocked', **target)['completed'])
        for kind, params, after, path in (('permissions', dict(permissions={'group_use': True}), record(use=1), 'permissions'),
                                          ('ownership', dict(owner_id=9), record(owner=9), 'ownership')):
            self.assertTrue(self.run_day2(kind, responses=[record(), {}, after], **params, **target)['completed'])
            self.assertEqual(self.writes()[0][1], 'instance-group/3/' + path)
            self.assertFalse(self.run_day2(kind, responses=[after], **params, **target)['changed'])
        self.refuses('does not expose its lock', 'lock', responses=[record(level='odd')], state='unlocked', **target)

    def test_lock_time_marks_a_lock_that_reads_as_unlocked(self):
        free, locked = ({'network': dict(id=3, lock=dict(locked=False, time=time))} for time in (None, '2026-12-23T18:00:00Z'))
        target = dict(resource_type='network', resource_id=3)
        self.assertTrue(self.run_day2('lock', responses=[free, {}, locked], state='locked', level='manage', **target)['completed'])
        self.assertFalse(self.run_day2('lock', responses=[locked], state='locked', level='manage', **target)['changed'])
        self.assertTrue(self.run_day2('lock', responses=[locked, {}, free], state='unlocked', **target)['completed'])

    def test_vm_lock_requires_level_and_observable_lock(self):
        target = dict(resource_type='vm', resource_id=7, state='locked')
        self.refuses('level is required', 'lock', vms=[vm()], **target)
        self.refuses('does not expose its lock', 'lock', vms=[vm()], level='all', **target)
        self.run_day2('lock', vms=[dict(vm(), lock=dict(locked=False)), dict(vm(), lock=dict(locked=True))], responses=[{}], level='all', **target)
        self.assertEqual(self.writes()[0][:2], ('PATCH', 'instance/7/lock'))

    def test_deploy_from_each_deployable_state(self):
        for state in ('pending', 'hold', 'stopped', 'undeployed'):
            with self.subTest(state=state):
                result = self.run_day2('vm_deploy', vms=[vm(state, 'init'), vm('pending', 'init'), vm('active', 'boot', host=2), vm(host=2)],
                                       responses=[{'host': {'id': 2}}, {}], vm_id=7, host_id=2)
                self.assertTrue(result['completed'])
                self.assertEqual(self.writes(), [('PATCH', 'instance/7/deploy', dict(host=2, enforce=True, datastore=-1, template=''))])

    def test_deploy_is_unchanged_on_target_and_never_migrates(self):
        self.assertFalse(self.run_day2('vm_deploy', vms=[vm(host=2)], vm_id=7, host_id=2)['changed'])
        self.refuses('use vm_migrate', 'vm_deploy', vms=[vm(host=3)], vm_id=7, host_id=2)
        self.refuses('requires a pending', 'vm_deploy', vms=[vm('off', 'init')], vm_id=7, host_id=2)

    def test_recover_retries_failures_and_protects_active_operations(self):
        failed, booting = vm('active', 'boot_failure'), vm('active', 'boot')
        result = self.run_day2('vm_recover', vms=[failed, failed, booting, vm()], responses=[{}], vm_id=7, operation='retry')
        self.assertTrue(result['completed'])
        self.assertEqual(self.writes(), [('PATCH', 'instance/7/recover', {'operation': 'retry'})])
        self.assertFalse(self.run_day2('vm_recover', vms=[vm()], vm_id=7, operation='retry')['changed'])
        self.refuses('still in progress', 'vm_recover', vms=[booting], vm_id=7, operation='failure')
        self.refuses('already failed', 'vm_recover', vms=[failed], vm_id=7, operation='failure')
        self.refuses('waiting for scheduling', 'vm_recover', vms=[vm('pending', 'init')], vm_id=7, operation='retry', force=True)
        result = self.run_day2('vm_recover', vms=[booting, booting, failed], responses=[{}], vm_id=7, operation='failure', force=True)
        self.assertTrue(result['completed'])

    def test_disk_image_save_waits_and_reuses_existing_name(self):
        target = dict(vm_id=7, disk_id=0, name='backup')
        saved = {'image': dict(id=0, name='backup')}
        result = self.run_day2('vm_disk_image', vms=[vm(), vm('active', 'hotplug_saveas'), vm()],
                               responses=[{'images': None}, {'image': 0}, ManifoldError('missing', status=404), saved], snapshot_id=2, **target)
        self.assertTrue(result['completed'])
        self.assertEqual(result['resource_id'], 0)
        self.assertEqual(self.writes(), [('POST', 'instance/7/disk/0/image', dict(name='backup', image_type='OS', snapshot=2))])
        result = self.run_day2('vm_disk_image', vms=[vm()], responses=[{'images': [saved['image']]}], **target)
        self.assertFalse(result['changed'])
        self.refuses('ambiguous', 'vm_disk_image', vms=[vm()], responses=[{'images': [saved['image'], dict(id=1, name='backup')]}], **target)
        self.refuses('disk does not exist', 'vm_disk_image', vms=[vm()], **{**target, 'disk_id': 3})
        with self.assertRaisesRegex(OperationError, 'without a usable image ID') as caught:
            self.run_day2('vm_disk_image', vms=[vm()], responses=[{'images': []}, {}], **target)
        self.assertTrue(caught.exception.result['changed'])

    def test_address_range_lifecycle(self):
        target = dict(network_id=5, ip='192.0.2.100')
        create = dict(target, type='ip4', size=50)
        result = self.run_day2('network_address_range', responses=[network(), {}, network(address_range())], **create)
        self.assertEqual((result['completed'], result['resource_id']), (True, 0))
        self.assertEqual(self.writes(), [('POST', 'network/5/address-range', {
            'template': 'AR = [ IP = "192.0.2.100", SIZE = "50", TYPE = "IP4" ]'})])
        self.assertFalse(self.run_day2('network_address_range', responses=[network(address_range())], **create)['changed'])
        self.run_day2('network_address_range', responses=[network(address_range()), {}, network(address_range(size=60))], **dict(target, size=60))
        self.assertEqual(self.writes(), [('PATCH', 'network/5/address-range', {'template': 'AR = [ AR_ID = "0", SIZE = "60" ]'})])
        absent = dict(target, state='absent')
        for extra, force, route in (({}, False, ''), ({}, True, '?force=true'), ({'parent_network_arid': '3'}, False, '/free')):
            self.run_day2('network_address_range', responses=[network(address_range(**extra)), {}, network()], force=force, **absent)
            self.assertEqual(self.writes(), [('DELETE', 'network/5/address-range/0' + route, None)])
        self.assertFalse(self.run_day2('network_address_range', responses=[network()], **absent)['changed'])

    def test_address_range_refuses_replacement_and_incomplete_creation(self):
        self.refuses('differing fields: mac, type', 'network_address_range', responses=[network(address_range())],
                     network_id=5, ip='192.0.2.100', type='ether', mac='02:00:00:00:00:01')
        self.refuses('requires type and size', 'network_address_range', responses=[network()], network_id=5, ip='192.0.2.1')
        self.refuses('ar_id is missing', 'network_address_range', responses=[network()], network_id=5, ar_id=4, type='ip4', size=1)
        self.refuses('Specify ar_id', 'network_address_range', network_id=5)

    def test_lease_hold_release_and_in_use_protection(self):
        target = dict(network_id=5, ip='192.0.2.101')

        def leased(**owner):
            return network(address_range(leases=[dict(dict(ip='192.0.2.101', mac='02:00:c0:00:02:65'), **owner)]))
        held, free = leased(instance=-1), network(address_range())
        self.assertTrue(self.run_day2('network_lease', responses=[free, {}, held], state='held', **target)['completed'])
        body = {'template': 'LEASES = [ IP = "192.0.2.101" ]'}
        self.assertEqual(self.writes(), [('PATCH', 'network/5/hold', body)])
        self.assertFalse(self.run_day2('network_lease', responses=[held], state='held', **target)['changed'])
        self.assertTrue(self.run_day2('network_lease', responses=[held, {}, free], state='released', **target)['completed'])
        self.assertEqual(self.writes(), [('PATCH', 'network/5/release', body)])
        self.assertFalse(self.run_day2('network_lease', responses=[free], state='released', **target)['changed'])
        for owner in (dict(instance=0), dict(instance=0, vnet=3), dict(instance=0, vrouter=2)):
            for state in ('held', 'released'):
                self.refuses('is leased', 'network_lease', responses=[leased(**owner)], state=state, **target)
        self.refuses('exactly one', 'network_lease', network_id=5, state='held')

    def test_image_snapshot_actions(self):
        target = dict(image_id=9, snapshot_id=1)
        self.assertTrue(self.run_day2('image_snapshot', responses=[image(0, 1), {}, image(0)], state='absent', **target)['completed'])
        self.assertEqual(self.writes(), [('DELETE', 'image/9/snapshot/1', None)])
        self.assertFalse(self.run_day2('image_snapshot', responses=[image()], state='absent', **target)['changed'])
        for state, route in (('restored', 'revert'), ('flattened', 'flatten')):
            result = self.run_day2('image_snapshot', responses=[image(1), {}], state=state, wait=False, **target)
            self.assertEqual((result['changed'], result['completed']), (True, False))
            self.assertEqual(self.writes(), [('PATCH', 'image/9/snapshot/1/' + route, None)])
            self.refuses('use wait: false', 'image_snapshot', state=state, **target)
            self.refuses('Snapshot does not exist', 'image_snapshot', responses=[image()], state=state, wait=False, **target)

    def test_check_mode_never_writes(self):
        cases = (
            ('vm_deploy', dict(vms=[vm('hold', 'init')], responses=[{'host': {'id': 2}}], vm_id=7, host_id=2)),
            ('vm_recover', dict(vms=[vm('active', 'boot_failure')], vm_id=7, operation='retry')),
            ('vm_disk_image', dict(vms=[vm()], responses=[{'images': []}], vm_id=7, disk_id=0, name='backup')),
            ('network_address_range', dict(responses=[network()], network_id=5, ip='192.0.2.1', type='ip4', size=1)),
            ('network_lease', dict(responses=[network()], network_id=5, ip='192.0.2.1')),
            ('image_snapshot', dict(responses=[image(1)], image_id=9, snapshot_id=1, state='absent')),
        )
        for kind, kwargs in cases:
            with self.subTest(kind=kind):
                result = self.run_day2(kind, check_mode=True, **kwargs)
                self.assertEqual((result['changed'], result['submitted']), (True, False))
                self.assertEqual(self.writes(), [])


if __name__ == '__main__':
    unittest.main()
