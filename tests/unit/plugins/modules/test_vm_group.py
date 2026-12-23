"""VM group resource contracts without a live HyperCloud deployment."""
import unittest
import unittest.mock
from unittest.mock import Mock

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_crud import ResourceOperation


def params(**extra):
    base = dict(resource_id=None, name='stack', user_id=None, group_id=None, state='present', attributes=None,
                wait=False, wait_timeout=6, poll_interval=1, roles=None, affined=None, anti_affined=None)
    base.update(extra)
    return base


class VMGroupTests(unittest.TestCase):
    def test_create_posts_role_vectors_to_instance_group(self):
        client = Mock()
        client.request.side_effect = [dict(instance_groups=[]), dict(group=3)]
        roles = [dict(name='web', policy='anti_affined', host_affined=None, host_anti_affined=[1, 2]),
                 dict(name='db', policy=None, host_affined=None, host_anti_affined=None)]
        result = ResourceOperation(client, params(roles=roles, anti_affined=['web', 'db']), 'vm_group').run()
        self.assertTrue(result['changed'])
        path, = client.request.call_args.args
        self.assertEqual(path, '/v2/cloud/instance-group')
        template = client.request.call_args.kwargs['body']['template']
        self.assertIn('ROLE = [ HOST_ANTI_AFFINED = "1,2", NAME = "web", POLICY = "ANTI_AFFINED" ]', template)
        self.assertIn('ROLE = [ NAME = "db" ]', template)
        self.assertIn('ANTI_AFFINED = "web,db"', template)
        self.assertIn('NAME = "stack"', template)

    def test_bad_roles_are_rejected(self):
        for extra in (dict(roles=[dict(name='a'), dict(name='a')]), dict(roles=[dict(name=' ')]),
                      dict(roles=[dict(name='a')], affined=['b'])):
            with self.assertRaises(ManifoldError):
                ResourceOperation(Mock(), params(**extra), 'vm_group')

    def test_collision_recovers_id_when_group_list_is_empty(self):
        # Live quirk: the instance-group list endpoint stays empty while the name check
        # still knows the group, so create fails with "already taken" and the module must
        # recover the ID and reconcile by ID instead of failing.
        client = Mock()
        client.request.side_effect = [
            dict(instance_groups=[]),
            ManifoldError('Manifold POST /v2/cloud/instance-group failed (HTTP 500). '
                          '{"code":500,"error":"NAME is already taken by VMGroup 12: internal error"}', status=500),
            dict(ID=12, Name='stack',
                 Roles={'Role': [{'Name': 'web', 'Policy': '', 'HostAffined': '', 'HostAntiAffined': '', 'ID': 0}]}),
        ]
        result = ResourceOperation(client, params(roles=[dict(name='web')]), 'vm_group').run()
        self.assertEqual(result['resource_id'], 12)
        self.assertFalse(result['changed'])
        self.assertTrue(result['completed'])

    def test_create_find_and_delete_with_bare_records(self):
        record = dict(ID=12, Name='stack', UID=0, GID=0, Roles={'Role': [{'Name': 'web', 'Policy': '', 'ID': 0}]})
        client = Mock()
        client.request.side_effect = [dict(instance_groups=[]), dict(group=12), record, record, record]
        result = ResourceOperation(client, params(wait=True, roles=[dict(name='web')]), 'vm_group').run()
        self.assertEqual((result['resource_id'], result['actions'], result['completed']), (12, ['create'], True))
        client.request.side_effect = [dict(instance_groups=[record]), record]
        self.assertFalse(ResourceOperation(client, params(roles=[dict(name='web')]), 'vm_group').run()['changed'])
        client.request.side_effect = [record, {}, ManifoldError('missing', status=404)]
        result = ResourceOperation(client, params(wait=True, name=None, resource_id=12, state='absent'), 'vm_group').run()
        self.assertEqual((result['actions'], result['completed']), (['delete'], True))

    def test_collision_with_a_differently_named_group_is_not_adopted(self):
        client = Mock()
        client.request.side_effect = [
            dict(instance_groups=[]),
            ManifoldError('Manifold POST failed (HTTP 500). NAME is already taken by VMGroup 12', status=500),
            dict(ID=12, Name='someone-else', Roles={'Role': {'Name': 'web', 'ID': 0}}),
        ]
        with self.assertRaises(ManifoldError):
            ResourceOperation(client, params(roles=[dict(name='web')]), 'vm_group').run()

    def test_timeout_names_the_fields_that_never_converged(self):
        client = Mock()
        stale = dict(id=12, name='stack', roles=[dict(name='web', id=0)])
        client.request.side_effect = [dict(instance_groups=[]), ManifoldError('NAME is already taken by VMGroup 12', status=400)] + \
            [dict(instance_group=stale)] * 40
        client.remember_secret = Mock()
        roles = [dict(name=name) for name in ('web', 'db', 'embed')]
        from ansible_collections.hypercloud.ansible.plugins.module_utils import wait
        with self.assertRaises(ManifoldError) as caught:
            with unittest.mock.patch.object(wait.time, 'monotonic', side_effect=[i * 100 for i in range(200)]), \
                    unittest.mock.patch.object(wait.time, 'sleep'):
                ResourceOperation(client, params(roles=roles, wait=True, wait_timeout=300), 'vm_group').run()
        self.assertIn('Not converged: ROLE', str(caught.exception))
        self.assertIn('desired 3 entries, observed 1', str(caught.exception))
