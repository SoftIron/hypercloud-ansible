"""VM group resource contracts without a live HyperCloud deployment."""
import unittest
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
        roles = [dict(name='web', policy='anti_affined', host_affined=None, host_anti_affined=[1, 2]), dict(name='db', policy=None, host_affined=None, host_anti_affined=None)]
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
