"""Router, tenant administration, default quota, and image state contracts."""
import unittest
from unittest.mock import Mock, patch

from ansible_collections.hypercloud.ansible.plugins.module_utils.administration import AdminOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_crud import ResourceOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.routers import RouterInstantiateOperation, RouterNicOperation, router_nics


NICS = '''KEEPALIVED_PASSWORD = "NIC = [ NIC_ID = 9 ]"
NIC = [
  FLOATING_IP = "YES",
  IP = "192.0.2.1",
  NETWORK = "lan ] \\"a\\", b",
  NETWORK_ID = "7",
  NIC_ID = "0" ]
NIC = [ NETWORK_ID = 8, NIC_ID = 1, SECURITY_GROUPS = "0,5" ]'''


class Base(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        sleeper = patch('ansible_collections.hypercloud.ansible.plugins.module_utils.wait.time.sleep')
        sleeper.start()
        self.addCleanup(sleeper.stop)

    def run_operation(self, factory, responses, *args, check_mode=False, **params):
        self.client.request.side_effect = responses
        self.client.request.reset_mock()
        params = dict(dict(wait=True, wait_timeout=30, poll_interval=1), **params)
        return factory(self.client, params, *args, check_mode=check_mode).run()

    def writes(self):
        return [(call.kwargs['method'], call.args[0], call.kwargs['body']) for call in self.client.request.call_args_list
                if call.kwargs.get('method', 'GET') != 'GET']


class RouterTests(Base):
    def router(self, **fields):
        return {'router': dict(dict(id=4, name='edge', instances=None, template_text=''), **fields)}

    def test_nic_vectors_are_parsed_from_template_text(self):
        first, second = router_nics({'template_text': NICS})
        self.assertEqual((first['NIC_ID'], first['NETWORK'], first['FLOATING_IP']), ('0', 'lan ] "a", b', 'YES'))
        self.assertEqual(second, {'NETWORK_ID': '8', 'NIC_ID': '1', 'SECURITY_GROUPS': '0,5'})
        self.assertEqual(router_nics({'template_text': ''}), [])
        with self.assertRaises(ManifoldError):
            router_nics({'template': {}})

    def test_nic_add_repeat_and_remove(self):
        result = self.run_operation(RouterNicOperation, [self.router(), {}, self.router(), self.router(template_text=NICS)],
                                    router_id=4, network_id=7, ip='192.0.2.1', floating_ip=True)
        self.assertEqual((result['resource_id'], result['completed']), (0, True))
        self.assertEqual(self.writes(), [('POST', '/v2/cloud/router/4/nic', {
            'template': 'NIC = [ FLOATING_IP = "YES", IP = "192.0.2.1", NETWORK_ID = "7" ]'})])
        for params in (dict(network_id=7, floating_ip=True), dict(nic_id=1, attributes={'SECURITY_GROUPS': '0,5'}), dict(network_id=9, state='absent')):
            with self.subTest(params=params):
                self.assertFalse(self.run_operation(RouterNicOperation, [self.router(template_text=NICS)], router_id=4, **params)['changed'])
        self.run_operation(RouterNicOperation, [self.router(template_text=NICS), None, self.router()], router_id=4, network_id=8, state='absent')
        self.assertEqual(self.writes(), [('DELETE', '/v2/cloud/router/4/nic/1', None)])

    def test_nic_differences_and_ambiguity_are_refused(self):
        twice = NICS + '\nNIC = [ NETWORK_ID = 8, NIC_ID = 2 ]'
        for params in (dict(network_id=7, floating_ip=False), dict(nic_id=1, ip='192.0.2.9'), dict(nic_id=5), dict(network_id=8)):
            with self.subTest(params=params), self.assertRaises(ManifoldError):
                self.run_operation(RouterNicOperation, [self.router(template_text=twice)], router_id=4, **params)
            self.assertEqual(self.writes(), [])
        for params in ({}, dict(network_id=1, attributes={'ip': 'x'})):
            with self.subTest(params=params), self.assertRaises(ManifoldError):
                self.run_operation(RouterNicOperation, [], router_id=4, **params)

    def test_instantiate_once(self):
        template = {'template': dict(id=12, name='vrouter')}
        result = self.run_operation(RouterInstantiateOperation, [
            self.router(), template, {'router': 4}, self.router(instances=[30]), self.router(instances=[30, 31])], router_id=4, template_id=12, count=2)
        self.assertEqual((result['instances'], result['completed'], result['resource_id']), ([30, 31], True, 4))
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/router/4/instantiate', dict(
            instances=2, instance_template=12, name='', pending=False, extra=''))])
        self.assertFalse(self.run_operation(RouterInstantiateOperation, [self.router(instances=[30])], router_id=4, template_id=12)['changed'])
        for responses in ([self.router(instances=[30])], [{'router': dict(id=4)}]):
            with self.assertRaises(ManifoldError):
                self.run_operation(RouterInstantiateOperation, responses, router_id=4, template_id=12, count=2)
            self.assertEqual(self.writes(), [])


class TenancyTests(Base):
    def test_group_admin(self):
        def group(admins):
            return {'group': dict(id=102, admins=admins)}

        self.run_operation(AdminOperation, [group(None), {}, group([8])], 'group_admin', group_id=102, user_id=8)
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/group/102/admin', {'user': 8})])
        self.run_operation(AdminOperation, [group([8]), None, group([])], 'group_admin', group_id=102, user_id=8, state='absent')
        self.assertEqual(self.writes(), [('DELETE', '/v2/cloud/group/102/admin/8', None)])
        with self.assertRaises(ManifoldError):
            self.run_operation(AdminOperation, [{'group': dict(id=102)}], 'group_admin', group_id=102, user_id=8)

    def test_primary_group(self):
        def user(group):
            return {'user': dict(id=8, group_id=group, groups=[1, 102])}

        self.run_operation(AdminOperation, [user(1), {}, user(102)], 'user_group', user_id=8, group_id=102, primary=True)
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/user/8/group/102', None)])
        self.assertFalse(self.run_operation(AdminOperation, [user(102)], 'user_group', user_id=8, group_id=102, primary=True)['changed'])
        with self.assertRaises(ManifoldError):
            self.run_operation(AdminOperation, [user(1)], 'user_group', user_id=8, group_id=102, primary=True, state='absent')

    def test_default_quota_never_writes_unset_limits_as_zero(self):
        before = {'quota': dict(instance_quota=dict(cpu=0, memory=2048, instances=0, instances_used=3), datastore_quota=[
            dict(id='1', size='0', images='5', images_used='2')])}
        after = {'quota': dict(instance_quota=dict(memory=2048, instances=10), datastore_quota=[dict(id='1', size='100', images='5')])}
        result = self.run_operation(AdminOperation, [before, {}, after], 'default_quota', resource_type='user',
                                    instance_quota={'instances': 10}, datastore_quota=[dict(id=1, size=100)])
        self.assertTrue(result['completed'])
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/user/quota', {
            'template': 'DATASTORE = [ ID = "1", IMAGES = "5", SIZE = "100" ]\nVM = [ MEMORY = "2048", VMS = "10" ]'})])
        empty = {'quota': dict(instance_quota=None, datastore_quota=None)}
        self.run_operation(AdminOperation, [empty], 'default_quota', resource_type='group', instance_quota={'instances': 1}, check_mode=True)


class ImageStateTests(Base):
    def image(self, state=1, kind=0):
        return {'image': dict(id=9, name='base', state=state, type=kind)}

    def test_disable_enable_and_type(self):
        self.run_operation(ResourceOperation, [self.image(), {}, {}, self.image(3, 2)], 'image', resource_id=9, enabled=False, image_type='DATABLOCK')
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/image/9/type', {'type': 'DATABLOCK'}), ('PATCH', '/v2/cloud/image/9/enable', {'enable': False})])
        self.run_operation(ResourceOperation, [self.image(3), {}, self.image()], 'image', resource_id=9, enabled=True)
        self.assertEqual(self.writes(), [('PATCH', '/v2/cloud/image/9/enable', {'enable': True})])
        # An image in use is enabled, and a busy one is observed until it settles.
        for responses in ([self.image(2)], [self.image(4), self.image(4), self.image(1), self.image(1)]):
            self.assertFalse(self.run_operation(ResourceOperation, responses, 'image', resource_id=9, enabled=True, image_type='OS')['changed'])

    def test_unsafe_or_unknown_states_are_refused(self):
        for state, enabled in ((2, False), (6, False), (5, True), (5, False), (99, True), (None, True)):
            with self.subTest(state=state, enabled=enabled), self.assertRaises(ManifoldError):
                self.run_operation(ResourceOperation, [self.image(state)], 'image', resource_id=9, enabled=enabled)
            self.assertEqual(self.writes(), [])

    def test_type_is_sent_at_creation(self):
        self.run_operation(ResourceOperation, [{'images': None}, {'image': 9}, self.image(1, 1), self.image(1, 1)], 'image',
                           name='base', datastore_id=1, image_type='CDROM')
        self.assertIn('TYPE = "CDROM"', self.writes()[0][2]['template'])
        self.assertEqual(len(self.writes()), 1)


if __name__ == '__main__':
    unittest.main()
