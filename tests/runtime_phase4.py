"""Exercise Phase 4 installed module payloads against a local HTTPS contract fixture."""
import copy
import json
import re
import unittest

import yaml
import runtime


# Explicit v2 envelope spellings, independent of collection implementation.
ENVELOPES = {
    'template': ('template', 'template', 'template'), 'image': ('image', 'images', 'image'),
    'network': ('network', 'networks', 'network'), 'security-group': ('security_group', 'security_group', 'security_group'),
    'router': ('router', 'routers', 'router'), 'market': ('market', 'market', 'market'),
    'market/app': ('application', 'applications', 'market_app'), 'user': ('user', 'users', 'user'),
    'group': ('group', 'groups', 'group'), 'host': ('host', 'hosts', 'host'),
}


def fields(raw):
    return {match.group(1): json.loads(match.group(2)) for match in re.finditer(
        r'([A-Z][A-Z0-9_]*)\s*=\s*("(?:[^"\\]|\\.)*")', raw)}


class Handler(runtime.Handler):
    records = {}
    writes = []
    next_id = 10
    vm = None
    acls = []

    def route(self):
        path = self.path.removeprefix('/manifold-api/v2/cloud/')
        path = re.sub(r'^market/\d+/app', 'market/app', path)
        root = 'market/app' if path.startswith('market/app') else path.partition('/')[0]
        rest = path[len(root):].strip('/').split('/') if path != root else []
        return root, rest

    def do_GET(self):
        if self.headers.get('Authorization') != 'token runtime-token':
            self.send_error(401)
            return
        root, parts = self.route()
        if root == 'instance':
            self.send_json({'instance': Handler.vm})
        elif root == 'acl':
            self.send_json({'acls': Handler.acls})
        elif root in ENVELOPES:
            single, plural, created = ENVELOPES[root]
            if not parts:
                self.send_json({plural: list(Handler.records[root].values()) or None})
            elif int(parts[0]) in Handler.records[root]:
                self.send_json({single: Handler.records[root][int(parts[0])]})
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def mutate(self):
        if self.headers.get('Authorization') != 'token runtime-token':
            self.send_error(401)
            return
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or '{}')
        Handler.writes.append((self.command, self.path, body))
        root, parts = self.route()
        if root == 'instance':
            self.child(parts[1:], body)
            self.send_json({'instance': 7})
            return
        if root == 'acl':
            if self.command == 'DELETE':
                Handler.acls[:] = [item for item in Handler.acls if item['id'] != int(parts[0])]
            else:
                Handler.acls.append(dict(id=0, **body))
            self.send_json({'acl': 0})
            return
        if not parts or parts[-1] == 'clone':
            identifier = Handler.next_id
            Handler.next_id += 1
            tree = fields(body.get('data', body.get('template', '')))
            record = dict(id=identifier, name=body.get('name', body.get('username', tree.pop('NAME', ''))),
                          user_id=1, group_id=2, template={'values': tree}, persistent=0, marketplace_id=4,
                          auth_driver=body.get('auth', 'core'), enabled=True, groups=[2], permissions={'owner': {'use': False}},
                          password='private-hash', login_token=['private-token'], template_text='TOKEN_PASSWORD=private-secret')
            if parts:
                record['template'] = copy.deepcopy(Handler.records[root][int(parts[0])]['template'])
            Handler.records[root][identifier] = record
            self.send_json({ENVELOPES[root][2]: identifier})
            return
        record = Handler.records[root][int(parts[0])]
        action = parts[1] if len(parts) > 1 else ''
        if not action:
            if self.command == 'DELETE':
                del Handler.records[root][int(parts[0])]
            else:
                record['template']['values'].update(fields(body.get('data', body.get('template', ''))))
        elif action == 'name':
            record['name'] = body['name']
        elif action == 'persistent':
            record['persistent'] = int(body['persistent'])
        elif action == 'enable':
            record['enabled'] = body['enable']
        elif action == 'ownership':
            for key, value in body.items():
                record[key + '_id'] = value
        elif action == 'permissions':
            for key, value in body['perms' if root == 'security-group' else 'permissions'].items():
                subject, right = key.split('_')
                record['permissions'].setdefault(subject, {})[right] = value
        elif action == 'quota':
            quota_keys = {'CPU': 'cpu', 'MEMORY': 'memory', 'VMS': 'instances'}
            record['instance_quota'] = {quota_keys[key]: int(value) for key, value in fields(body['template']).items()}
        elif action == 'group':
            group = int(parts[2])
            if self.command == 'DELETE':
                record['groups'].remove(group)
            else:
                record['groups'].append(group)
        elif action == 'status':
            record['state'] = {'enabled': 2, 'disabled': 4, 'offline': 8}[body['status']]
        else:
            self.send_error(400)
            return
        self.send_json({ENVELOPES[root][2]: record['id']})

    def child(self, parts, body):
        route = parts[0]
        if route == 'move':
            Handler.vm['history_records'].append(dict(sequence_number=1, host_id=body['host']))
            return
        if route == 'disk' and len(parts) > 2 and parts[2] == 'snapshot':
            collection, key, data = Handler.vm['snapshots'][0]['snapshot'], 'id', {'name': body.get('description')}
            tail = parts[3:]
        else:
            key = {'disk': 'disk_id', 'nic': 'id', 'snapshot': 'snapshot_id', 'schedule': 'id'}[route]
            collection = Handler.vm['template'][{'schedule': 'sched_action'}.get(route, route)]
            tail = parts[1:]
            if route == 'snapshot':
                data = {'name': body.get('snapshot')}
            else:
                data = {name.lower(): value for name, value in fields(body.get(route, body.get('template', ''))).items()}
        if self.command == 'POST':
            data[key] = 0 if not collection else 1
            collection.append(data)
        elif self.command == 'DELETE':
            collection[:] = [item for item in collection if str(item[key]) != tail[0]]
        elif tail and tail[-1] == 'size':
            collection[0]['size'] = body['size']
        elif route == 'schedule':
            collection[0].update(data)
        elif not tail or tail[-1] != 'revert':
            raise AssertionError('Unexpected child mutation')

    do_POST = mutate
    do_PATCH = mutate
    do_DELETE = mutate


class Phase4RuntimeTests(unittest.TestCase):
    command = runtime.RuntimeTests.command

    @classmethod
    def setUpClass(cls):
        original = runtime.Handler
        runtime.Handler = Handler
        try:
            runtime.RuntimeTests.setUpClass.__func__(cls)
        finally:
            runtime.Handler = original

    @classmethod
    def tearDownClass(cls):
        runtime.RuntimeTests.tearDownClass.__func__(cls)

    def setUp(self):
        Handler.records = {kind: {} for kind in ENVELOPES}
        Handler.records['host'][2] = dict(id=2, name='node', state=2, host_share={'max_cpu': 800})
        Handler.vm = dict(id=7, name='disposable', state='active', lcm_state='running',
                          template=dict(disk=[], nic=[], snapshot=[], sched_action=[]),
                          snapshots=[dict(disk_id=0, snapshot=[])], history_records=[dict(sequence_number=0, host_id=1)])
        Handler.acls = []
        Handler.next_id = 10
        Handler.writes = []

    def play(self, tasks):
        playbook = self.work / 'phase4.yml'
        play = dict(hosts='localhost', connection='local', gather_facts=False,
                    vars={'ansible_python_interpreter': '{{ ansible_playbook_python }}'}, tasks=tasks)
        playbook.write_text(yaml.safe_dump([play]))
        return self.command('ansible-playbook', '-i', 'localhost,', str(playbook))

    def task(self, kind, register=None, **params):
        task = {'hypercloud.ansible.' + kind: dict(validate_certs=False, **params)}
        if register:
            task['register'] = register
        return task

    def assert_that(self, *expressions):
        return {'ansible.builtin.assert': {'that': list(expressions)}}

    def test_resource_families_creation_idempotency_deletion_and_check_mode(self):
        tasks = []
        kinds = ['template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app', 'user', 'group']
        for kind in kinds:
            extra = {'image': {'datastore_id': 0}, 'marketplace_app': {'market_id': 4},
                     'user': {'target_password': 'runtime-new-password'}}.get(kind, {})
            params = dict(name='runtime-' + kind, attributes={'CUSTOM': 'initial'}, **extra)
            tasks.extend([dict(self.task(kind, 'prediction', **params), check_mode=True),
                          self.assert_that('prediction.changed', 'not prediction.submitted'),
                          self.task(kind, 'created', **params), self.task(kind, 'repeated', **params),
                          self.assert_that('created.completed', 'not repeated.changed')])
            if kind == 'user':
                tasks.extend([self.task('user_info', 'info', resource_id='{{ created.resource_id }}'),
                              self.assert_that("'password' not in info.users[0]", "'login_token' not in info.users[0]",
                                               "'template_text' not in info.users[0]")])
            if kind in ('template', 'image', 'security_group'):
                clone = dict(extra)
                clone.pop('target_password', None)
                tasks.extend([self.task(kind, 'cloned', name='runtime-clone', source_id='{{ created.resource_id }}', **clone),
                              self.assert_that('cloned.completed'),
                              self.task(kind, resource_id='{{ cloned.resource_id }}', state='absent')])
            tasks.extend([self.task(kind, 'updated', resource_id='{{ created.resource_id }}', attributes={'CUSTOM': 'updated'}),
                          self.task(kind, 'repeated', resource_id='{{ created.resource_id }}', attributes={'CUSTOM': 'updated'}),
                          self.assert_that('updated.completed', 'not repeated.changed'),
                          self.task(kind, 'deleted', resource_id='{{ created.resource_id }}', state='absent'),
                          self.task(kind, 'repeated', resource_id='{{ created.resource_id }}', state='absent'),
                          self.assert_that('deleted.completed', 'not repeated.changed')])
        self.play(tasks)
        self.assertEqual(sum(method == 'POST' for method, path, body in Handler.writes), 12)
        self.assertTrue(all(not records for kind, records in Handler.records.items() if kind != 'host'))

    def test_children_and_administration_through_installed_payloads(self):
        tasks = []
        for kind, params in [('vm_disk', dict(target='vdb', size=1024)),
                             ('vm_nic', dict(mac='02:00:00:00:00:01', network_id=4)),
                             ('vm_snapshot', dict(name='backup')), ('vm_disk_snapshot', dict(name='backup', disk_id=0)),
                             ('vm_schedule', dict(action='poweroff', time=2000000000))]:
            tasks.extend([dict(self.task(kind, 'prediction', vm_id=7, **params), check_mode=True),
                          self.assert_that('prediction.changed', 'not prediction.submitted'),
                          self.task(kind, 'created', vm_id=7, **params), self.task(kind, 'repeated', vm_id=7, **params),
                          self.assert_that('created.completed', 'not repeated.changed')])
        tasks.extend([self.task('vm_disk', 'grown', vm_id=7, item_id=0, size=2048),
                      self.assert_that('grown.completed'), self.task('vm_migrate', 'moved', vm_id=7, host_id=2),
                      self.task('vm_migrate', 'same_host', vm_id=7, host_id=2),
                      self.assert_that('moved.completed', 'not same_host.changed')])
        # Remove disk snapshots before the parent disk.
        for kind, params in [('vm_disk_snapshot', {'disk_id': 0}), ('vm_snapshot', {}), ('vm_schedule', {}), ('vm_nic', {}), ('vm_disk', {})]:
            tasks.extend([self.task(kind, 'removed', vm_id=7, item_id=0, state='absent', **params),
                          self.task(kind, 'repeated', vm_id=7, item_id=0, state='absent', **params),
                          self.assert_that('removed.completed', 'not repeated.changed')])
        tasks.extend([self.task('user', 'subject', name='runtime-user', target_password='runtime-new-password'),
                      self.task('group', 'group', name='runtime-group')])
        admin = [
            ('ownership', dict(resource_type='template', resource_id=42, owner_id=9)),
            ('permissions', dict(resource_type='template', resource_id=42, permissions={'owner_use': True})),
            ('permissions', dict(resource_type='security_group', resource_id=42, permissions={'owner_use': True})),
            ('quota', dict(resource_type='user', resource_id='{{ subject.resource_id }}', instance_quota={'instances': 10})),
            ('user_group', dict(user_id='{{ subject.resource_id }}', group_id='{{ group.resource_id }}')),
            ('host', dict(host_id=2, status='disabled', expected_state='4')),
            ('acl', dict(user=4294967297, resource=8589934593, rights=1, zone=0)),
        ]
        Handler.records['template'][42] = dict(id=42, name='base', user_id=1, group_id=2, permissions={'owner': {'use': False}})
        Handler.records['security-group'][42] = dict(id=42, name='rules', permissions={'owner': {'use': False}})
        for kind, params in admin:
            tasks.extend([self.task(kind, 'changed_result', **params), self.task(kind, 'same', **params),
                          self.assert_that('changed_result.completed', 'not same.changed')])
        for kind in ('security_group', 'router', 'marketplace', 'marketplace_app', 'user', 'group', 'host'):
            tasks.append(self.task(kind + '_info'))
        self.play(tasks)
        self.assertEqual(sum(path.endswith('/move') for method, path, body in Handler.writes), 1)
        self.assertEqual(sum(path.endswith('/status') for method, path, body in Handler.writes), 1)
        self.assertEqual(Handler.vm['template']['disk'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
