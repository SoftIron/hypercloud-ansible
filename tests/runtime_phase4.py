"""Exercise Phase 4 installed module payloads against a local HTTPS contract fixture."""
import base64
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
    'datastore': ('datastore', 'datastore', 'datastore'), 'cluster': ('cluster', 'cluster', None),
    'datacenter': ('datacenter', 'datacenters', None), 'zone': ('zone', 'zones', None),
    'instance-group': ('instance_group', 'instance_groups', 'group'),
}


def fields(raw):
    return {match.group(1): json.loads(match.group(2)) for match in re.finditer(
        r'([A-Z][A-Z0-9_]*)\s*=\s*("(?:[^"\\]|\\.)*")', raw)}


class Handler(runtime.Handler):
    records = {}
    writes = []
    next_id = 10
    vm = None
    instances = {}
    boot_error = None
    acls = []
    upload = None
    default_quota = {}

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
            if not parts:
                self.send_json({'instances': list(Handler.instances.values())})
            elif int(parts[0]) in Handler.instances:
                self.send_json({'instance': Handler.instances[int(parts[0])]})
            else:
                self.send_error(404)
        elif root == 'acl':
            self.send_json({'acls': Handler.acls})
        elif root == 'system':
            self.send_json({'version': '7.0.0'})
        elif parts == ['quota']:
            self.send_json({'quota': {'instance_quota': Handler.default_quota}})
        elif root in ENVELOPES:
            single, plural, created = ENVELOPES[root]
            if root == 'instance-group':
                # This endpoint returns bare records with other field names, and its list can stay empty.
                if parts and int(parts[0]) not in Handler.records[root]:
                    self.send_error(404)
                else:
                    self.send_json(Handler.records[root][int(parts[0])] if parts else {plural: None})
            elif not parts:
                self.send_json({plural: list(Handler.records[root].values()) or None})
            elif int(parts[0]) in Handler.records[root]:
                self.send_json({single: Handler.records[root][int(parts[0])]})
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def tus(self, status, **headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name.replace('_', '-'), str(value))
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_HEAD(self):
        self.tus(200, Upload_Offset=len(Handler.upload['data']), Upload_Length=Handler.upload['size'])

    def upload_request(self):
        data = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        if self.headers.get('Tus-Resumable') != '1.0.0':
            self.send_error(412)
        elif self.command == 'POST':
            name = base64.b64decode(self.headers['Upload-Metadata'].split()[1]).decode()
            Handler.upload = dict(size=int(self.headers['Upload-Length']), name=name, data=b'', failures=1)
            self.tus(201, Location='https://upload.invalid/files/' + 'ab' * 16)
        elif self.headers['Content-Type'] != 'application/offset+octet-stream' or int(self.headers['Upload-Offset']) != len(Handler.upload['data']):
            self.send_error(409)
        elif Handler.upload['data'] and Handler.upload['failures']:
            # Keep part of the chunk, as an interrupted connection would.
            Handler.upload['failures'] -= 1
            Handler.upload['data'] += data[:100]
            self.send_error(502)
        else:
            Handler.upload['data'] += data
            self.tus(204, Upload_Offset=len(Handler.upload['data']))

    def mutate(self):
        if self.headers.get('Authorization') != 'token runtime-token':
            self.send_error(401)
            return
        if '/v3-preview/upload' in self.path:
            self.upload_request()
            return
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or '{}')
        Handler.writes.append((self.command, self.path, body))
        root, parts = self.route()
        if root == 'instance':
            Handler.vm = Handler.instances[int(parts[0])]
        if root == 'instance' and parts[-1] == 'image':
            Handler.records['image'][77] = dict(id=77, name=body['name'], state=1, type=2)
            self.send_json({'image': 77})
            return
        if root == 'instance':
            self.child(parts[1:], body)
            self.send_json({'instance': int(parts[0])})
            return
        if root == 'acl':
            if self.command == 'DELETE':
                Handler.acls[:] = [item for item in Handler.acls if item['id'] != int(parts[0])]
            else:
                Handler.acls.append(dict(id=0, **body))
            self.send_json({'acl': 0})
            return
        if parts == ['quota']:
            Handler.default_quota['instances'] = int(fields(body['template'])['VMS'])
            self.send_json({'quota': {}})
            return
        if root == 'instance-group':
            self.vm_group(parts, body)
            return
        if not parts or parts[-1] == 'clone':
            if root == 'user' and not body.get('gids'):
                self.send_error(500, 'parameter that is supposed to be an array is not (-501)')
                return
            identifier = Handler.next_id
            Handler.next_id += 1
            tree = fields(body.get('data', body.get('template', '')))
            record = dict(id=identifier, name=body.get('name', body.get('username', tree.pop('NAME', ''))),
                          user_id=1, group_id=body.get('gids', [2])[0], template={'values': tree}, persistent=0, marketplace_id=4,
                          auth_driver=body.get('auth', 'core'), enabled=True, groups=body.get('gids', [2]), permissions={'owner': {'use': False}},
                          state=1, type=['OS', 'CDROM', 'DATABLOCK'].index(tree.get('TYPE', 'OS')), admins=[], arpool=[],
                          instance_quota={'instances': 0, 'cpu': 0}, lock={'locked': False},
                          password='private-hash', login_token=['private-token'], template_text='TOKEN_PASSWORD=private-secret')
            if root == 'router':
                record['instances'] = None
            if parts:
                record['template'] = copy.deepcopy(Handler.records[root][int(parts[0])]['template'])
            Handler.records[root][identifier] = record
            self.send_json({ENVELOPES[root][2]: identifier})
            return
        record = Handler.records[root][int(parts[0])]
        action = parts[1] if len(parts) > 1 else ''
        if not action:
            if self.command == 'DELETE':
                if root in ('image', 'security-group') and any(self.uses(vm, root, parts[0]) for vm in Handler.instances.values()):
                    self.send_error(409)
                    return
                for identifier in record.get('instances') or []:
                    Handler.instances.pop(identifier, None)
                del Handler.records[root][int(parts[0])]
            else:
                record['template']['values'].update(fields(body.get('data', body.get('template', ''))))
        elif action == ('rename' if root == 'security-group' else 'name'):
            record['name'] = body['name']
        elif action == 'persistent':
            record['persistent'] = int(body['persistent'])
        elif action == 'enable':
            record['enabled'] = body['enable']
            record['state'] = 1 if body['enable'] else 3
        elif action == 'type':
            record['type'] = {'OS': 0, 'CDROM': 1, 'DATABLOCK': 2}[body['type']]
        elif action == 'admin':
            if self.command == 'DELETE':
                record['admins'].remove(int(parts[2]))
            else:
                record['admins'].append(body['user'])
        elif action == 'instantiate':
            source = Handler.records['template'][body['instance_template']] if root == 'router' else record
            if (source['template']['values'].get('VROUTER') == 'YES') != (root == 'router'):
                self.send_error(500, 'virtual router templates and routers must be used together')
                return
            if root == 'template':
                self.send_json({'template': self.start(body['name'], body['hold'], fields(body['data']), record['id'])})
                return
            record['instances'] = [self.start(body['name'].replace('%i', str(number)), body['pending'], {}, source['id'])
                                   for number in range(body['instances'])]
        elif action == 'nic':
            record['template_text'] = ''
            if self.command == 'POST':
                record['template_text'] = body['template'].replace('[ ', '[\n  NIC_ID = "0", ')
        elif action == ('chown' if root == 'security-group' else 'ownership'):
            for key, value in body.items():
                record[key + '_id'] = value
        elif action == ('chmod' if root == 'security-group' else 'permissions'):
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
            elif self.command == 'PATCH':
                record['group_id'] = group
            else:
                record['groups'].append(group)
        elif action == 'status':
            record['state'] = {'enabled': 2, 'disabled': 4, 'offline': 8}[body['status']]
        elif action in ('lock', 'unlock'):
            record['lock'] = {'locked': body.get('level') == 'use', 'time': '2026-12-23T18:00:00Z' if action == 'lock' else None}
        elif action == 'address-range':
            data = fields(body.get('template', ''))
            if self.command == 'POST':
                record['arpool'].append(dict(arid='0', ip=data['IP'], type=data['TYPE'], size=int(data['SIZE']), leases=[]))
            elif self.command == 'PATCH':
                record['arpool'][int(data['AR_ID'])]['size'] = int(data['SIZE'])
            else:
                record['arpool'].clear()
        elif action == 'hold':
            record['arpool'][0]['leases'].append(dict(ip=fields(body['template'])['IP'], instance=-1))
        elif action == 'release':
            record['arpool'][0]['leases'].clear()
        elif action == 'snapshot':
            if self.command == 'DELETE':
                record['snapshots']['snapshot'].clear()
        else:
            self.send_error(400)
            return
        self.send_json({ENVELOPES[root][2]: record['id']})

    def vm_group(self, parts, body):
        records = Handler.records['instance-group']
        if not parts:
            name, role = re.findall(r'NAME = "([^"]*)"', body['template'])
            for identifier, record in records.items():
                if record['Name'] == name:
                    data = json.dumps({'code': 500, 'error': 'NAME is already taken by VMGroup {}: internal error'.format(identifier)}).encode()
                    self.send_response(500)
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            identifier, Handler.next_id = Handler.next_id, Handler.next_id + 1
            records[identifier] = dict(ID=identifier, UID=0, GID=0, Name=name, Lock=dict(Locked=0, Owner=0, Time=0, ReqID=0),
                                       Roles={'Role': [dict(ID=0, Name=role, Policy='', HostAffined='', HostAntiAffined='')]},
                                       Permissions={subject + right: 0 for subject in ('Owner', 'Group', 'Other') for right in 'UMA'})
            self.send_json({'group': identifier})
            return
        record, action = records[int(parts[0])], parts[1] if len(parts) > 1 else 'delete'
        if action == 'delete':
            del records[int(parts[0])]
        elif action == 'permissions':
            for key, value in body['permissions'].items():
                subject, right = key.split('_')
                record['Permissions'][subject.title() + right[0].upper()] = int(value)
        elif action == 'ownership':
            record.update({{'user': 'UID', 'group': 'GID'}[key]: value for key, value in body.items()})
        else:
            record['Lock'].update(Locked=2 if action == 'lock' else 0, Time=1766512800 if action == 'lock' else 0)
        self.send_json({'group': int(parts[0])})

    @staticmethod
    def uses(vm, root, identifier):
        if root == 'image':
            return any(str(disk.get('image_id')) == identifier for disk in vm['template']['disk'])
        return any(identifier in nic.get('security_groups', '').split(',') for nic in vm['template']['nic'])

    @staticmethod
    def start(name, hold, data, template):
        identifier = Handler.next_id
        Handler.next_id += 1
        Handler.instances[identifier] = dict(
            id=identifier, name=name, user_id=1, group_id=2, state='hold' if hold else 'active', lcm_state='init' if hold else 'running',
            template=dict(template_id=template, disk=[dict(disk_id=0, image_id=data['IMAGE_ID'], persistent=False)] if 'IMAGE_ID' in data else [],
                          nic=[dict(id=0, network_id=data['NETWORK_ID'], security_groups='0')] if 'NETWORK_ID' in data else []),
            history_records=[], lock={'locked': False, 'time': None})
        return identifier

    def child(self, parts, body):
        route = parts[0]
        if route in ('lock', 'unlock'):
            Handler.vm['lock'] = {'locked': body.get('level') == 'use', 'time': '2026-12-23T18:00:00Z' if route == 'lock' else None}
            return
        if route == 'action':
            if body['action'] == 'terminate-hard':
                del Handler.instances[Handler.vm['id']]
            else:
                Handler.vm.update(state={'poweroff-hard': 'off'}[body['action']], lcm_state='init')
            return
        if route == 'recover' and body['operation'] == 'delete':
            del Handler.instances[Handler.vm['id']]
            return
        if route == 'recover':
            Handler.vm['lcm_state'] = 'running'
            return
        if route == 'deploy' and Handler.boot_error:
            Handler.vm.update(state='active', lcm_state='boot_failure', user_template={'error': Handler.boot_error})
            return
        if route == 'deploy':
            Handler.vm.update(state='active', lcm_state='running')
            Handler.vm['history_records'].append(dict(sequence_number=1, host_id=body['host']))
            return
        if route == 'nic' and 'security-group' in parts:
            Handler.vm['template']['nic'][0]['security_groups'] += ',' + parts[3]
            return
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
    tearDown = runtime.RuntimeTests.tearDown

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
        Handler.instances = {7: Handler.vm}
        Handler.boot_error = None
        Handler.acls = []
        Handler.default_quota = {'instances': 0, 'cpu': 0}
        Handler.next_id = 10
        Handler.writes = []

    def play(self, tasks, *options):
        playbook = self.work / 'phase4.yml'
        play = dict(hosts='localhost', connection='local', gather_facts=False,
                    vars={'ansible_python_interpreter': '{{ ansible_playbook_python }}'}, tasks=tasks)
        playbook.write_text(yaml.safe_dump([play]))
        return self.command('ansible-playbook', '-i', 'localhost,', *options, str(playbook))

    def task(self, kind, register=None, **params):
        task = {'hypercloud.ansible.' + kind: dict(validate_certs=False, **params)}
        if register:
            task['register'] = register
        return task

    def assert_that(self, *expressions):
        return {'ansible.builtin.assert': {'that': list(expressions)}}

    def test_infrastructure_families_creation_idempotency_deletion_and_check_mode(self):
        self.families(['template', 'image', 'network', 'security_group'], creations=7)

    def test_tenant_and_market_families_creation_idempotency_deletion_and_check_mode(self):
        self.families(['router', 'marketplace', 'marketplace_app', 'user', 'group'], creations=5)

    def families(self, kinds, creations):
        tasks = []
        for kind in kinds:
            extra = {'image': {'datastore_id': 0}, 'marketplace_app': {'market_id': 4},
                     'user': {'target_password': 'runtime-new-password', 'group_ids': [2]}}.get(kind, {})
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
                          self.assert_that('updated.completed', 'not repeated.changed')])
            if kind not in ('user', 'group'):
                tasks.extend([self.task(kind, 'renamed', resource_id='{{ created.resource_id }}', name='runtime-renamed'),
                              self.assert_that("renamed.actions == ['rename']", 'renamed.completed')])
            tasks.extend([self.task(kind, 'deleted', resource_id='{{ created.resource_id }}', state='absent'),
                          self.task(kind, 'repeated', resource_id='{{ created.resource_id }}', state='absent'),
                          self.assert_that('deleted.completed', 'not repeated.changed')])
        self.play(tasks)
        self.assertEqual(sum(method == 'POST' for method, path, body in Handler.writes), creations)
        self.assertTrue(all(not records for kind, records in Handler.records.items() if kind != 'host'))

    def test_vm_children_and_migration_through_installed_payloads(self):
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
        self.play(tasks)
        self.assertEqual(sum(path.endswith('/move') for method, path, body in Handler.writes), 1)
        self.assertEqual(Handler.vm['template']['disk'], [])

    def test_administration_through_installed_payloads(self):
        tasks = [self.task('user', 'subject', name='runtime-user', target_password='runtime-new-password', group_ids=[2]),
                 self.task('group', 'group', name='runtime-group')]
        admin = [
            ('ownership', dict(resource_type='template', resource_id=42, owner_id=9)),
            ('permissions', dict(resource_type='template', resource_id=42, permissions={'owner_use': True})),
            ('permissions', dict(resource_type='security_group', resource_id=42, permissions={'owner_use': True})),
            ('ownership', dict(resource_type='security_group', resource_id=42, owner_id=9)),
            ('ownership', dict(resource_type='marketplace_app', resource_id=42, owner_id=9)),
            ('permissions', dict(resource_type='marketplace_app', resource_id=42, permissions={'owner_use': True})),
            ('quota', dict(resource_type='user', resource_id='{{ subject.resource_id }}', instance_quota={'instances': 10})),
            ('user_group', dict(user_id='{{ subject.resource_id }}', group_id='{{ group.resource_id }}')),
            ('host', dict(host_id=2, status='disabled', expected_state='4')),
            ('acl', dict(user=4294967297, resource=8589934593, rights=1, zone=0)),
        ]
        Handler.records['template'][42] = dict(id=42, name='base', user_id=1, group_id=2, permissions={'owner': {'use': False}})
        Handler.records['security-group'][42] = dict(id=42, name='rules', user_id=1, group_id=2, permissions={'owner': {'use': False}})
        Handler.records['market/app'][42] = dict(id=42, name='app', user_id=1, group_id=2, marketplace_id=4, permissions={'owner': {'use': False}})
        for kind, params in admin:
            tasks.extend([self.task(kind, 'changed_result', **params), self.task(kind, 'same', **params),
                          self.assert_that('changed_result.completed', 'not same.changed')])
        for kind in ('security_group', 'router', 'marketplace', 'marketplace_app', 'user', 'group', 'host'):
            tasks.append(self.task(kind + '_info'))
        self.play(tasks)
        self.assertEqual(sum(path.endswith('/status') for method, path, body in Handler.writes), 1)

    def day2(self, *cases):
        """Predict, apply, and repeat each case; the repeat must be unchanged."""
        tasks = []
        for kind, params in cases:
            tasks.extend([dict(self.task(kind, 'prediction', **params), check_mode=True),
                          self.assert_that('prediction.changed', 'not prediction.submitted'),
                          self.task(kind, 'applied', **params), self.task(kind, 'repeated', **params),
                          self.assert_that('applied.completed', 'applied.changed', 'not repeated.changed')])
        self.play(tasks)

    def test_image_upload_resumes_and_registers_staged_file(self):
        content = bytes(range(256)) * 10240
        source = self.work / 'disk.img'
        source.write_bytes(content)
        Handler.records['datastore'] = {1: dict(id=1, name='default', template={'staging_dir': '/staging/tmp'})}
        self.day2(('image_upload', dict(src=str(source), name='uploaded', datastore_id=1, chunk_size=1, poll_interval=0.1,
                                        image_type='CDROM', attributes={'DESCRIPTION': 'runtime'})))
        self.assertEqual((Handler.upload['data'] == content, Handler.upload['name'], Handler.upload['failures']), (True, 'disk.img', 0))
        (method, path, body), = Handler.writes
        self.assertEqual((method, path, body['datastore']), ('POST', '/manifold-api/v2/cloud/image', 1))
        self.assertEqual(fields(body['template']), dict(NAME='uploaded', TYPE='CDROM', DESCRIPTION='runtime', PATH='/staging/tmp/' + 'ab' * 16))

    def test_routers_tenancy_images_and_platform_discovery(self):
        Handler.records['router'][4] = dict(id=4, name='edge', instances=None, template_text='KEEPALIVED_ID = "1"')
        Handler.records['template'][12] = dict(id=12, name='vrouter', template={'values': {'VROUTER': 'YES'}})
        Handler.records['user'][8] = dict(id=8, name='ada', group_id=1, groups=[1, 102])
        Handler.records['group'][102] = dict(id=102, name='tenant', admins=[])
        Handler.records['image'][9] = dict(id=9, name='base', state=1, type=0)
        for kind in ('cluster', 'datacenter', 'zone'):
            Handler.records[kind][0] = dict(id=0, name='default')
        self.day2(('router_nic', dict(router_id=4, network_id=7, ip='192.0.2.1', floating_ip=True)),
                  ('router_instantiate', dict(router_id=4, template_id=12, count=2)),
                  ('router_nic', dict(router_id=4, network_id=7, state='absent')),
                  ('group_admin', dict(group_id=102, user_id=8)),
                  ('group_admin', dict(group_id=102, user_id=8, state='absent')),
                  ('user_group', dict(user_id=8, group_id=102, primary=True)),
                  ('default_quota', dict(resource_type='user', instance_quota={'instances': 10})),
                  ('image', dict(resource_id=9, image_type='DATABLOCK', enabled=False)),
                  ('image', dict(resource_id=9, enabled=True)))
        tasks = [self.task('system_info', 'system'), self.assert_that("system.version == '7.0.0'")]
        for kind in ('cluster', 'datacenter', 'zone'):
            for selector in (dict(name='default'), dict(resource_id=0)):
                tasks.extend([self.task(kind + '_info', 'info', **selector), self.assert_that('info.%ss | length == 1' % kind)])
        self.play(tasks)

    def test_short_attribute_values_do_not_mask_resource_ids(self):
        Handler.next_id = 110
        output = self.play([self.task('image', 'image', name='small', datastore_id=1, attributes={'SIZE': 10, 'NOTE': 'private-attribute'}),
                            self.assert_that('image.resource_id == 110', "image.actions == ['create']",
                                             "image.invocation.module_args.attributes == 'VALUE_SPECIFIED_IN_NO_LOG_PARAMETER'"),
                            self.task('image', 'image', resource_id='{{ image.resource_id }}', enabled=False),
                            self.assert_that('image.completed'), {'ansible.builtin.debug': {'var': 'image'}}], '-vvv', '-e', 'ansible_inject_invocation=true')
        self.assertNotIn('private-attribute', output)

    def live_playbook(self, name, **variables):
        """Run an opt-in live playbook against the fixture; IDs start at 100 to resemble a real deployment."""
        Handler.next_id = 100
        options = [item for key, value in variables.items() for item in ('-e', '{}={}'.format(key, value))]
        self.command('ansible-playbook', '-i', 'localhost,', str(runtime.ROOT / 'tests/integration' / name),
                     '-e', 'hypercloud_validate_certs=false', '-e', 'hypercloud_test_name=ansible-test-fixture', *options)

    def test_live_platform_playbook(self):
        for kind in ('cluster', 'datacenter', 'zone'):
            Handler.records[kind][0] = dict(id=0, name='default')
        self.live_playbook('platform.yml', hypercloud_platform_test='true', hypercloud_datastore_id=1, hypercloud_network_id=5)
        self.assertEqual((Handler.records['image'], Handler.records['router']), ({}, {}))

    def test_live_tenancy_playbook(self):
        Handler.records['network'][14] = dict(id=14, name='tenant', vnmad='802.1Q', phydev='bond0', vlanid='12')
        self.live_playbook('tenancy.yml', hypercloud_tenancy_test='true', hypercloud_vlan_id=77, hypercloud_reference_network_id=14)
        self.assertEqual((Handler.records['user'], Handler.records['group'], list(Handler.records['network'])), ({}, {}, [14]))
        created, = [body for method, path, body in Handler.writes if method == 'POST' and path.endswith('/network')]
        self.assertEqual(fields(created['template']), dict(
            NAME='ansible-test-fixture', VN_MAD='802.1Q', PHYDEV='bond0', BRIDGE='ansibletest0', VLAN_ID='77'))

    def test_live_compute_playbook(self):
        self.live_playbook('compute.yml', hypercloud_compute_test='true', hypercloud_datastore_id=1, hypercloud_network_id=5)
        self.assertEqual(list(Handler.instances), [7])
        self.assertTrue(all(not records for kind, records in Handler.records.items() if kind != 'host'), Handler.records)
        deployed, = [body for method, path, body in Handler.writes if path.endswith('/deploy')]
        self.assertEqual(deployed['host'], 2)

    def test_failed_boot_reports_reason_and_forced_deletion(self):
        Handler.vm.update(state='hold', lcm_state='init', history_records=[])
        Handler.boot_error = 'Error deploying virtual machine: fixture reason'
        absent = dict(vm_id=7, state='absent', disk_policy='discard_nonpersistent')
        self.play([dict(self.task('vm_deploy', 'deployed', vm_id=7, host_id=2), ignore_errors=True),
                   self.assert_that('deployed is failed', "'active/boot_failure' in deployed.msg", "'fixture reason' in deployed.msg"),
                   dict(self.task('vm', 'refused', **absent), ignore_errors=True),
                   self.assert_that('refused is failed', 'not refused.mutation_attempted', "'force: true' in refused.msg"),
                   dict(self.task('vm', 'predicted', force=True, **absent), check_mode=True),
                   self.assert_that("predicted.actions == ['recover_delete']", 'not predicted.submitted'),
                   self.task('vm', 'deleted', force=True, **absent), self.task('vm', 'repeated', force=True, **absent),
                   self.assert_that('deleted.completed', 'deleted.changed', 'not repeated.changed')])
        self.assertEqual(Handler.instances, {})

    def test_day2_vm_operations(self):
        Handler.vm.update(state='hold', lcm_state='init', history_records=[], lock={'locked': False})
        Handler.vm['template'].update(disk=[dict(disk_id=0)], nic=[dict(id=0, security_groups='0')])
        self.day2(('vm_deploy', dict(vm_id=7, host_id=2)),
                  ('vm_nic', dict(vm_id=7, item_id=0, security_groups=[12])),
                  ('vm_disk_image', dict(vm_id=7, disk_id=0, name='saved')),
                  ('lock', dict(resource_type='vm', resource_id=7, level='manage')),
                  ('lock', dict(resource_type='vm', resource_id=7, state='unlocked')))
        Handler.vm['lcm_state'] = 'boot_failure'
        self.day2(('vm_recover', dict(vm_id=7, operation='retry')))

    def test_day2_network_and_image_operations(self):
        Handler.records['network'][5] = dict(id=5, name='lan', arpool=[], lock={'locked': False})
        Handler.records['image'][9] = dict(id=9, name='base', snapshots=dict(snapshot=[dict(id=1)]))
        address = dict(network_id=5, ip='192.0.2.100')
        self.day2(('network_address_range', dict(type='ip4', size=50, **address)),
                  ('network_address_range', dict(size=60, **address)),
                  ('network_lease', address), ('network_lease', dict(state='released', **address)),
                  ('network_address_range', dict(state='absent', force=True, **address)),
                  ('lock', dict(resource_type='network', resource_id=5, level='all')))
        self.play([self.task('image_snapshot', 'restored', image_id=9, snapshot_id=1, state='restored', wait=False),
                   self.assert_that('restored.submitted', 'not restored.completed')])
        self.day2(('image_snapshot', dict(image_id=9, snapshot_id=1, state='absent')))


if __name__ == '__main__':
    unittest.main(verbosity=2)
