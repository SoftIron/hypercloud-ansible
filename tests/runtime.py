"""Exercise installed collection payloads and inventory against a local HTTPS API."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
import re
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent


SPEC = json.loads((ROOT / 'tests/fixtures/manifold_v2_swagger.json').read_text())
ROUTES = [(method, re.compile(re.sub(r'\{[^}]+\}', '[0-9]+', path.rstrip('/').replace('{upload}', '[0-9a-f]+')) + '/?')) for method, path in (
    operation.split() for operation in SPEC['operations'] + list(SPEC['unpublished']))]


def published(method, path):
    """Whether the v2 swagger (or a documented exception) lists this request."""
    path = path.partition('?')[0].removeprefix('/manifold-api')
    return any(method == verb and route.fullmatch(path) for verb, route in ROUTES)


class Handler(BaseHTTPRequestHandler):
    unpublished = []
    actions = []
    vm_sequence = None
    after_action = None
    provisioning = False
    provision_vm = None
    provision_mutations = []
    inventory_payloads = None
    inventory_reads = []

    def log_message(self, *args):
        pass

    def parse_request(self):
        if not super().parse_request():
            return False
        if not published(self.command, self.path):
            Handler.unpublished.append(self.command + ' ' + self.path)
            self.send_error(404)
            return False
        return True

    def send_json(self, payload):
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def provisioning_get(self):
        path = self.path.removeprefix('/manifold-api/v2/cloud/')
        if path == 'instance':
            return {'instances': [Handler.provision_vm] if Handler.provision_vm else []}
        if path == 'instance/101':
            if Handler.provision_vm is None:
                self.send_error(404)
                return None
            return {'instance': Handler.provision_vm}
        kind, separator, identifier = path.partition('/')
        if kind in ('template', 'network', 'image', 'datastore') and identifier in ('', '42'):
            record = dict(id=42, name='base', uid=1, gid=2)
            key = kind if identifier or kind in ('template', 'datastore') else kind + 's'
            return {key: record if identifier else [record]}
        self.send_error(404)
        return None

    def provisioning_patch(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        Handler.provision_mutations.append((self.path, body))
        path = self.path.removeprefix('/manifold-api/v2/cloud/')
        raw = body.get('data', body.get('template', ''))
        fields = {match.group(1): json.loads(match.group(2)) for match in re.finditer(
            r'^([A-Z][A-Z0-9_]*) = ("(?:[^"\\]|\\.)*")$', raw, re.MULTILINE
        )}
        if path == 'template/42/instantiate':
            Handler.provision_vm = dict(
                id=101, name=body['name'], user_id=1, group_id=2,
                state='hold' if body['hold'] else 'active', lcm_state='init' if body['hold'] else 'running',
                template=dict(template_id=42, cpu=float(fields.pop('CPU', 1)), vcpu=int(fields.pop('VCPU', 1)),
                              memory=int(fields.pop('MEMORY', 1024)), disk=[dict(persistent=False)], context=dict(values={})),
                user_template=dict(values=fields),
            )
            self.send_json({'template': 101})
            return
        record = Handler.provision_vm
        if record is None or not path.startswith('instance/101/'):
            self.send_error(404)
            return
        if path.endswith('/size'):
            if record['state'] != 'off':
                self.send_error(409)
                return
            for key, value in fields.items():
                record['template'][key.lower()] = float(value) if key == 'CPU' else int(value)
        elif path.endswith('/template'):
            if body['merge'] is not True:
                self.send_error(400)
                return
            record['user_template']['values'].update(fields)
        elif path.endswith('/name'):
            record['name'] = body['name']
        elif path.endswith('/action'):
            action = body['action']
            record['state'] = {'resume': 'active', 'poweroff': 'off', 'terminate': 'done', 'terminate-hard': 'done'}[action]
            record['lcm_state'] = 'running' if action == 'resume' else 'init'
        else:
            self.send_error(404)
            return
        self.send_json({'instance': 101})

    def do_GET(self):
        if self.headers.get('Authorization') != 'token runtime-token':
            self.send_error(401)
            return
        if Handler.inventory_payloads is not None and self.path in ('/manifold-api/v2/cloud/instance', '/manifold-api/v2/cloud/host'):
            key = 'instances' if self.path.endswith('/instance') else 'hosts'
            Handler.inventory_reads.append(key)
            self.send_json({key: Handler.inventory_payloads.get(key)})
            return
        if Handler.provisioning:
            payload = self.provisioning_get()
            if payload is not None:
                self.send_json(payload)
            return
        if self.path == '/manifold-api/v2/cloud/instance':
            payload = {'instances': [{'id': 7, 'name': 'web', 'state': 'poweroff', 'ip': '192.0.2.7'}]}
        elif self.path == '/manifold-api/v2/cloud/instance/7':
            if Handler.vm_sequence is None:
                record = {'id': 7, 'name': 'web', 'state': 'poweroff'}
            else:
                record = Handler.vm_sequence[0]
                if len(Handler.vm_sequence) > 1:
                    Handler.vm_sequence.pop(0)
                if isinstance(record, int):
                    self.send_error(record)
                    return
            payload = {'instance': record}
        elif self.path == '/manifold-api/v2/cloud/host':
            payload = {'hosts': [{'id': 2, 'name': 'node', 'ip': '192.0.2.2'}]}
        else:
            self.send_error(404)
            return
        data = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_PATCH(self):
        if Handler.provisioning and self.headers.get('Authorization') == 'token runtime-token':
            self.provisioning_patch()
            return
        if self.path != '/manifold-api/v2/cloud/instance/7/action' or self.headers.get('Authorization') != 'token runtime-token':
            self.send_error(404)
            return
        self.actions.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        if Handler.after_action is not None:
            Handler.vm_sequence = list(Handler.after_action)
        self.send_response(204)
        self.end_headers()


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='hypercloud-runtime-')
        cls.work = Path(cls.temp.name)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
        now = datetime.now(timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
                .sign(key, hashes.SHA256()))
        (cls.work / 'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (cls.work / 'key.pem').write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cls.work / 'cert.pem', cls.work / 'key.pem')
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.env = dict(os.environ, HYPERCLOUD_URL=f'https://127.0.0.1:{cls.server.server_port}',
                       HYPERCLOUD_TOKEN='runtime-token', ANSIBLE_NOCOLOR='1')

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def tearDown(self):
        # A 404 can look like legitimate absence, so report unpublished requests explicitly.
        requests, Handler.unpublished[:] = list(Handler.unpublished), []
        self.assertEqual(requests, [], 'Requests missing from the v2 swagger')

    def command(self, *args):
        result = subprocess.run([str(BIN / args[0]), *args[1:]], cwd=self.work, env=self.env,
                                text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_collection_and_legacy_inventory(self):
        for plugin in ('hypercloud.ansible.hypercloud', 'hypercloud_inventory'):
            source = self.work / 'test.hypercloud.yml'
            source.write_text(f'plugin: {plugin}\nvalidate_certs: false\nhostname_format: name\n')
            self.env['ANSIBLE_INVENTORY_PLUGINS'] = str(ROOT / 'inventory_plugins')
            output = json.loads(self.command('ansible-inventory', '-i', str(source), '--list'))
            self.assertEqual(output['hypercloud_vms']['hosts'], ['web'])
            address = output['_meta']['hostvars']['web']['ansible_host']
            if isinstance(address, dict):
                address = address['__ansible_unsafe']
            self.assertEqual(address, '192.0.2.7')
            self.assertEqual(output['hypercloud_hosts']['hosts'], ['node'])

    def test_module_payloads_check_mode_and_legacy_module(self):
        Handler.actions.clear()
        playbook = self.work / 'runtime.yml'
        for module_name in ('hypercloud.ansible.hypercloud_vm', 'hypercloud_vm'):
            playbook.write_text(f'''- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{{{ ansible_playbook_python }}}}"
  tasks:
    - name: List using environment credentials
      {module_name}:
        validate_certs: false
      register: listing
    - ansible.builtin.assert:
        that:
          - not listing.changed
          - listing.vms[0].id == 7
    - name: Predict a power change
      {module_name}:
        validate_certs: false
        vm_id: 7
        state: running
      check_mode: true
      register: prediction
    - ansible.builtin.assert:
        that:
          - prediction.changed
          - prediction.action == 'resume'
    - name: Submit a power change
      {module_name}:
        validate_certs: false
        vm_id: 7
        state: running
      register: power
    - ansible.builtin.assert:
        that:
          - power.changed
          - power.action == 'resume'
          - power.vms[0].state == 'poweroff'
''')
            self.env['ANSIBLE_LIBRARY'] = str(ROOT / 'library')
            self.command('ansible-playbook', '-i', 'localhost,', str(playbook))
        self.assertEqual(Handler.actions, [{'action': 'resume'}, {'action': 'resume'}])

    def test_dedicated_modules_with_polling_failure_context_and_existing_transition(self):
        off = dict(id=7, name='web', state='off', lcm_state='init')
        running = dict(id=7, name='web', state='active', lcm_state='running')
        boot = dict(id=7, name='web', state='active', lcm_state='boot')
        failure = dict(id=7, name='web', state='active', lcm_state='boot_failure')
        cases = [
            ([off], [boot, running], True, True, False, None),
            ([boot, running], None, False, True, False, None),
            ([off], [failure], True, False, True, 'boot_failure'),
            ([off], [boot], True, False, True, 'boot'),
            ([off], [403], True, False, True, 'init'),
        ]
        try:
            for initial, after, changed, completed, failed, last_lcm in cases:
                with self.subTest(after=after, changed=changed):
                    Handler.vm_sequence = list(initial)
                    Handler.after_action = after
                    Handler.actions.clear()
                    playbook = self.work / 'dedicated.yml'
                    playbook.write_text("""- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{ ansible_playbook_python }}"
  tasks:
    - hypercloud.ansible.vm_info:
        validate_certs: false
        name: web
      check_mode: true
      register: discovery
    - ansible.builtin.assert:
        that:
          - not discovery.changed
          - discovery.vms[0].id == 7
    - hypercloud.ansible.vm_power:
        validate_certs: false
        vm_id: 7
        state: running
        wait_timeout: 0.5
        poll_interval: 0.01
      register: power
      ignore_errors: true
    - ansible.builtin.copy:
        content: "{{ power | to_json }}"
        dest: "{{ result_path }}"
        mode: '0600'
""")
                    result_path = self.work / 'result.json'
                    self.command('ansible-playbook', '-i', 'localhost,', str(playbook),
                                 '-e', json.dumps({'result_path': str(result_path)}))
                    result = json.loads(result_path.read_text())
                    self.assertEqual(result.get('failed', False), failed)
                    self.assertEqual(result['changed'], changed)
                    self.assertEqual(result['completed'], completed)
                    self.assertEqual(result['submitted'], changed)
                    self.assertEqual(len(Handler.actions), int(changed))
                    if last_lcm:
                        self.assertEqual(result['last_lcm_state'], last_lcm)
                    if completed:
                        self.assertEqual(result['vm']['lcm_state'], 'running')
        finally:
            Handler.vm_sequence = None
            Handler.after_action = None

    def test_dedicated_power_check_mode_has_no_mutations(self):
        try:
            Handler.vm_sequence = [dict(id=7, state='off', lcm_state='init')]
            Handler.actions.clear()
            playbook = self.work / 'dedicated-check.yml'
            playbook.write_text("""- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{ ansible_playbook_python }}"
  tasks:
    - hypercloud.ansible.vm_power:
        validate_certs: false
        vm_id: 7
        state: running
      register: prediction
    - ansible.builtin.assert:
        that:
          - prediction.changed
          - not prediction.submitted
          - not prediction.completed
          - prediction.action == 'resume'
""")
            self.command('ansible-playbook', '-i', 'localhost,', str(playbook), '--check')
            self.assertEqual(Handler.actions, [])
        finally:
            Handler.vm_sequence = None

    def test_provisioning_lifecycle_through_installed_ansible_modules(self):
        Handler.provisioning = True
        Handler.provision_vm = None
        Handler.provision_mutations = []
        try:
            playbook = self.work / 'provision.yml'
            playbook.write_text("""- hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{ ansible_playbook_python }}"
  tasks:
    - hypercloud.ansible.template_info:
        validate_certs: false
      register: templates
    - hypercloud.ansible.network_info:
        validate_certs: false
      register: networks
    - hypercloud.ansible.image_info:
        validate_certs: false
      register: images
    - hypercloud.ansible.datastore_info:
        validate_certs: false
      register: datastores
    - ansible.builtin.assert:
        that:
          - templates.templates[0].id == 42
          - networks.networks[0].id == 42
          - images.images[0].id == 42
          - datastores.datastores[0].id == 42
    - hypercloud.ansible.vm:
        validate_certs: false
        name: phase3
        template_id: 42
      check_mode: true
      register: prediction
    - ansible.builtin.assert:
        that:
          - prediction.changed
          - not prediction.submitted
          - prediction.vm_id == none
    - hypercloud.ansible.vm:
        validate_certs: false
        name: phase3
        template_id: 42
        memory: 1024
        metadata:
          ENV: development
      register: created
    - hypercloud.ansible.vm:
        validate_certs: false
        name: phase3
        template_id: 42
        memory: 1024
        metadata:
          ENV: development
      register: repeated
    - ansible.builtin.assert:
        that:
          - created.changed
          - created.completed
          - created.vm_id == 101
          - not repeated.changed
    - hypercloud.ansible.vm:
        validate_certs: false
        vm_id: "{{ created.vm_id }}"
        name: phase3-renamed
        memory: 2048
        metadata:
          ENV: production
        allow_shutdown: true
      register: updated
    - hypercloud.ansible.vm:
        validate_certs: false
        vm_id: "{{ created.vm_id }}"
        name: phase3-renamed
        memory: 2048
        metadata:
          ENV: production
        allow_shutdown: true
      register: repeated_update
    - ansible.builtin.assert:
        that:
          - updated.changed
          - updated.completed
          - updated.vm.state == 'active'
          - updated.vm.template.memory == 2048
          - not repeated_update.changed
    - hypercloud.ansible.vm:
        validate_certs: false
        vm_id: "{{ created.vm_id }}"
        state: absent
        disk_policy: discard_nonpersistent
      check_mode: true
      register: deletion_prediction
    - ansible.builtin.assert:
        that:
          - deletion_prediction.changed
          - not deletion_prediction.submitted
    - hypercloud.ansible.vm:
        validate_certs: false
        vm_id: "{{ created.vm_id }}"
        state: absent
        disk_policy: discard_nonpersistent
      register: deleted
    - hypercloud.ansible.vm:
        validate_certs: false
        vm_id: "{{ created.vm_id }}"
        state: absent
        disk_policy: discard_nonpersistent
      register: repeated_delete
    - ansible.builtin.assert:
        that:
          - deleted.changed
          - deleted.completed
          - not repeated_delete.changed
""")
            self.command('ansible-playbook', '-i', 'localhost,', str(playbook), '--diff')
            paths = [path for path, body in Handler.provision_mutations]
            self.assertEqual(len(paths), 7)
            self.assertEqual(sum(path.endswith('/instantiate') for path in paths), 1)
            self.assertEqual(sum(path.endswith('/size') for path in paths), 1)
        finally:
            Handler.provisioning = False
            Handler.provision_vm = None
            Handler.provision_mutations = []

    def test_walkthrough_examples_with_saved_settings_and_vm_only_inventory(self):
        # Copy examples to an isolated project: never load a user's local settings.
        project = self.work / 'walkthrough'
        examples = project / 'examples'
        settings = examples / 'group_vars'
        settings.mkdir(parents=True)
        (settings / 'all.yml').write_text('hypercloud_validate_certs: false\n')
        for name in ('quickstart.yml', 'inventory_report.yml', 'delete_vm.yml'):
            (examples / name).write_text((ROOT / 'examples' / name).read_text())
        Handler.actions.clear()
        self.command('ansible-doc', '-l', 'hypercloud.ansible')
        for selection in ({}, {'hypercloud_vm_id': 7}, {'hypercloud_vm_name': 'web'}):
            self.command('ansible-playbook', '-i', 'localhost,', str(examples / 'quickstart.yml'), '-e', json.dumps(selection))
        self.command('ansible', 'localhost', '-i', 'localhost,', '-c', 'local', '-m', 'hypercloud.ansible.vm_info',
                     '-a', 'validate_certs=false', '-e', json.dumps({'ansible_python_interpreter': str(BIN / 'python')}))
        source = project / 'local.hypercloud.yml'
        sample = (ROOT / 'inventory_examples/quickstart.hypercloud.yml').read_text()
        source.write_text(sample.replace('validate_certs: true', 'validate_certs: false'))
        inventory = json.loads(self.command('ansible-inventory', '-i', str(source), '--list'))
        inventory_name, = inventory['hypercloud_vms']['hosts']
        self.assertTrue(inventory_name.endswith('_vm_7'))
        self.assertNotIn('hypercloud_hosts', inventory)
        self.command('ansible-inventory', '-i', str(source), '--graph')
        self.command('ansible-inventory', '-i', str(source), '--host', inventory_name)
        output = self.command('ansible-playbook', '-i', str(source), str(examples / 'inventory_report.yml'), '--limit', inventory_name)
        self.assertIn('web', output)
        self.assertEqual(Handler.actions, [])
        Handler.provisioning = True
        Handler.provision_vm = dict(id=101, name='ansible-test-walkthrough', state='active', lcm_state='running',
                                    template=dict(disk=[dict(persistent=False)]))
        Handler.provision_mutations = []
        try:
            selection = json.dumps(dict(hypercloud_vm_id=101, hypercloud_disk_policy='discard_nonpersistent'))
            args = ('ansible-playbook', '-i', 'localhost,', str(examples / 'delete_vm.yml'), '-e', selection)
            self.command(*args, '--check')
            self.assertEqual(Handler.provision_mutations, [])
            self.command(*args)
            self.command(*args)
            self.assertEqual(len(Handler.provision_mutations), 1)
            self.assertEqual(Handler.provision_mutations[0][1], {'action': 'terminate'})
        finally:
            Handler.provisioning = False
            Handler.provision_vm = None
            Handler.provision_mutations = []

    def test_inventory_construction_security_cache_refresh_and_stable_ids(self):
        import yaml
        source = self.work / 'advanced.hypercloud.yml'
        cache_dir = self.work / 'inventory-cache'
        options = dict(plugin='hypercloud.ansible.hypercloud', validate_certs=False, include_hosts=False, strict=True,
                       cache=True, cache_plugin='ansible.builtin.jsonfile', cache_connection=str(cache_dir), cache_timeout=3600,
                       vm_filters={'state': 'active'}, address_fields=['template.nic.0.ip'],
                       compose={'ansible_user': "'clouduser'", 'walkthrough_name': 'hypercloud_vm.name'},
                       groups={'production': "hypercloud_vm.template['values'].ENV == 'prod'"},
                       keyed_groups=[{'key': 'hypercloud_vm.state', 'prefix': 'state'}])
        source.write_text(yaml.safe_dump(options))
        values = {'ENV': 'prod', 'API_TOKEN': 'sensitive-marker', 'INJECT': '{{ lookup("env", "HYPERCLOUD_TOKEN") }}'}
        primary = dict(id=0, name='duplicate', state='active', password='sensitive-marker',
                       template=dict(context={'PASSWORD': 'sensitive-marker'}, values=values, nic=[{'ip': '192.0.2.20'}]))
        secondary = dict(id=1, name='duplicate', state='active', template={'values': {'ENV': 'dev'}})
        Handler.inventory_payloads = {'instances': [primary, secondary, dict(id=2, name='ignored', state='off')], 'hosts': []}
        Handler.inventory_reads = []
        try:
            first = self.command('ansible-inventory', '-i', str(source), '--list')

            def plain(value):
                return value.get('__ansible_unsafe', value)

            listing = json.loads(first, object_hook=plain)
            names = listing['hypercloud_vms']['hosts']
            self.assertEqual(len(names), 2)
            first_name = next(name for name in names if name.endswith('_vm_0'))
            variables = listing['_meta']['hostvars'][first_name]
            self.assertEqual(variables['ansible_host'], '192.0.2.20')
            self.assertEqual(variables['ansible_user'], 'clouduser')
            self.assertEqual(listing['production']['hosts'], [first_name])
            self.assertEqual(sorted(listing['state_active']['hosts']), sorted(names))
            self.assertNotIn('sensitive-marker', first)
            self.assertNotIn('runtime-token', first)
            self.assertEqual(Handler.inventory_reads, ['instances'])
            cached_files = list(cache_dir.glob('*'))
            self.assertTrue(cached_files)
            self.assertNotIn('sensitive-marker', ''.join(path.read_text() for path in cached_files if path.is_file()))
            self.assertNotIn('runtime-token', ''.join(path.read_text() for path in cached_files if path.is_file()))
            Handler.inventory_payloads['instances'].reverse()
            Handler.inventory_payloads['instances'][-1]['name'] = 'renamed'
            self.command('ansible-inventory', '-i', str(source), '--list')
            self.assertEqual(Handler.inventory_reads, ['instances'])
            refreshed = json.loads(self.command('ansible-inventory', '-i', str(source), '--flush-cache', '--list'), object_hook=plain)
            self.assertEqual(Handler.inventory_reads, ['instances', 'instances'])
            self.assertEqual(sorted(refreshed['hypercloud_vms']['hosts']), sorted(names))
            self.assertEqual(refreshed['_meta']['hostvars'][first_name]['hypercloud_vm']['name'], 'renamed')
            options['cache_timeout'] = 1
            source.write_text(yaml.safe_dump(options))
            import time
            time.sleep(1.1)
            self.command('ansible-inventory', '-i', str(source), '--list')
            self.assertEqual(len(Handler.inventory_reads), 3)
            options['include_fields'] = ['state']
            options['groups'], options['keyed_groups'], options['compose'] = {}, [], {}
            source.write_text(yaml.safe_dump(options))
            minimized = self.command('ansible-inventory', '-i', str(source), '--list')
            self.assertEqual(len(Handler.inventory_reads), 4)
            self.assertNotIn('192.0.2.20', minimized)
            options['cache_timeout'] = 0
            options['vm_filters'] = {}
            Handler.inventory_payloads = {'instances': None, 'hosts': None}
            source.write_text(yaml.safe_dump(options))
            empty = json.loads(self.command('ansible-inventory', '-i', str(source), '--list'))
            self.assertEqual(empty.get('_meta', {}).get('hostvars', {}), {})
            self.command('ansible', 'localhost', '-i', 'localhost,', '-c', 'local', '-m', 'hypercloud.ansible.vm_info',
                         '-a', 'validate_certs=false', '-e', json.dumps({'ansible_python_interpreter': str(BIN / 'python')}))
        finally:
            Handler.inventory_payloads = None
            Handler.inventory_reads = []


if __name__ == '__main__':
    unittest.main(verbosity=2)
