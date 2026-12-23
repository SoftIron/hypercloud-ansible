# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verified ownership, permissions, quotas, ACL, host, and placement operations."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import Operation
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import action_route, resource_records, RESOURCE_PATHS
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import classify
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import normalize, matches, render


PERMISSION_KEYS = {subject + '_' + right for subject in ('owner', 'group', 'other') for right in ('use', 'manage', 'admin')}
VM_QUOTA = {'cpu': 'CPU', 'memory': 'MEMORY', 'running_cpu': 'RUNNING_CPU', 'running_memory': 'RUNNING_MEMORY',
            'running_instances': 'RUNNING_VMS', 'system_disk_size': 'SYSTEM_DISK_SIZE', 'instances': 'VMS'}


class AdminOperation(Operation):
    def __init__(self, client, params, kind, check_mode=False):
        super().__init__(client, params, check_mode)
        self.kind = kind
        target = params.get('resource_type', 'user')
        if kind == 'vm_migrate':
            target = 'vm'
            self.identifier = params['vm_id']
        elif kind == 'host':
            target = 'host'
            self.identifier = params['host_id']
        elif kind == 'user_group':
            target = 'user'
            self.identifier = params['user_id']
        elif kind == 'group_admin':
            target = 'group'
            self.identifier = params['group_id']
        self.target = target
        self.root = '/v2/cloud/' + ('instance' if target == 'vm' else RESOURCE_PATHS.get(target, target))
        self.path = self.root if kind == 'default_quota' else self.root + '/' + str(self.identifier)
        if kind == 'permissions':
            permissions = params.get('permissions') or {}
            if not permissions or set(permissions) - PERMISSION_KEYS or any(not isinstance(value, bool) for value in permissions.values()):
                raise ManifoldError('permissions must contain supplied owner/group/other use/manage/admin booleans')
        if kind == 'ownership' and params.get('owner_id') is None and params.get('group_id') is None:
            raise ManifoldError('Supply owner_id or group_id')

    def read(self):
        if self.kind == 'default_quota':
            payload = self.client.request(self.path + '/quota', deadline=self.deadline)
            record = payload.get('quota') if isinstance(payload, dict) else None
            if not isinstance(record, dict):
                raise ManifoldError('Unexpected default quota response')
            self.observation = record
            return record
        if self.target == 'vm':
            record = self.client.vms(self.identifier, deadline=self.deadline)[0]
        else:
            record = resource_records(self.client, self.target, self.identifier, deadline=self.deadline)[0]
        if record.get('id') != self.identifier:
            raise ManifoldError('Resource read returned an unexpected ID')
        self.observation = record
        return record

    def apply(self, label, path, body, predicate, method='PATCH'):
        if predicate(self.observation):
            return self.result(completed=True)
        self.write(label, path, body, method)
        if self.check or not self.p.get('wait', True):
            return self.result()
        self.poll(self.read, predicate)
        return self.result(completed=True)

    def ownership(self):
        body = {}
        if self.p.get('owner_id') is not None:
            body['user'] = self.p['owner_id']
        if self.p.get('group_id') is not None:
            body['group'] = self.p['group_id']

        def reached(record):
            return all(str(record.get('user_id', record.get('uid')) if key == 'user' else record.get('group_id', record.get('gid'))) == str(value)
                       for key, value in body.items())
        return self.apply('ownership', self.path + '/' + action_route(self.target, 'ownership'), body, reached)

    def permissions(self):
        desired = self.p['permissions']

        def reached(record):
            permissions = record.get('permissions', {})
            return all(permissions.get(key.split('_')[0], {}).get(key.split('_')[1]) == value for key, value in desired.items())
        field = 'perms' if self.target == 'security_group' else 'permissions'
        return self.apply('permissions', self.path + '/' + action_route(self.target, 'permissions'), {field: desired}, reached)

    def lock(self):
        wanted = self.p.get('state', 'locked') == 'locked'
        if wanted and self.p.get('level') is None:
            raise ManifoldError('level is required to lock a resource')

        def reached(record):
            lock = record.get('lock')
            if not isinstance(lock, dict) or not isinstance(lock.get('locked'), bool):
                raise ManifoldError('Resource response does not expose its lock')
            # Some locks read as locked: false but still carry the time at which they were taken.
            return (lock['locked'] or bool(lock.get('time'))) == wanted
        if wanted:
            return self.apply('lock', self.path + '/lock', {'level': self.p['level'], 'test': False}, reached)
        return self.apply('unlock', self.path + '/unlock', None, reached)

    def quota(self):
        desired, payload = {}, {}
        vm = self.p.get('instance_quota') or {}
        if set(vm) - VM_QUOTA.keys():
            raise ManifoldError('Unknown instance_quota key or usage counter; only quota limits can be managed')
        if vm:
            desired['instance_quota'] = vm
            payload['VM'] = {VM_QUOTA[key]: value for key, value in vm.items()}
        for kind, allowed in (('datastore', {'id', 'size', 'images'}), ('network', {'id', 'leases'}), ('image', {'id', 'running_instances'})):
            records = self.p.get(kind + '_quota') or []
            seen = set()
            for record in records:
                if 'id' not in record or set(record) - allowed or str(record['id']) in seen:
                    raise ManifoldError('Quota entries require unique IDs and supported limit keys')
                seen.add(str(record['id']))
            if records:
                desired[kind + '_quota'] = records
                payload[kind.upper()] = normalize(records)
        if not desired:
            raise ManifoldError('Supply at least one quota limit')
        for name, limits in desired.items():
            rows = limits if isinstance(limits, list) else [limits]
            for row in rows:
                for key, value in row.items():
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < (0 if key == 'id' else -2):
                        raise ManifoldError('Quota limits must be numeric, with -1/-2 allowed for platform quota sentinels')
        # Preserve omitted limit fields within each supplied quota record.
        merged = {}
        record = self.observation
        # Default quotas report unset limits as zero, which must not be written back as real zero limits.
        default = self.kind == 'default_quota'

        def preserved(row, names):
            return {key: value for key, value in row.items() if key in names and not (default and key != 'id' and matches(value, 0))}
        for kind, limits in desired.items():
            section = {'instance_quota': 'VM', 'datastore_quota': 'DATASTORE', 'network_quota': 'NETWORK', 'image_quota': 'IMAGE'}[kind]
            if kind == 'instance_quota':
                old = preserved(record.get(kind) or {}, VM_QUOTA)
                if all(matches(value, 0) for value in old.values()):
                    # A subject without VM quotas also reads as all zeros; writing those back would block its VMs.
                    old = {}
                old.update(limits)
                merged[section] = {VM_QUOTA[key]: value for key, value in old.items()}
            else:
                rows = []
                allowed = {'datastore_quota': {'id', 'size', 'images'}, 'network_quota': {'id', 'leases'}, 'image_quota': {'id', 'running_instances'}}[kind]
                for target in limits:
                    old = next((item for item in (record.get(kind) or []) if str(item.get('id')) == str(target['id'])), {})
                    row = preserved(old, allowed)
                    row.update(target)
                    if kind == 'image_quota':
                        row = {('RUNNING_VMS' if key == 'running_instances' else key.upper()): value for key, value in row.items()}
                    rows.append(row)
                merged[section] = rows

        def reached(current):
            for kind, limits in desired.items():
                if isinstance(limits, dict):
                    if not matches(normalize(current.get(kind) or {}), normalize(limits)):
                        return False
                else:
                    for target in limits:
                        old = next((item for item in (current.get(kind) or []) if str(item.get('id')) == str(target['id'])), None)
                        if old is None or not matches(normalize(old), normalize(target)):
                            return False
            return True
        return self.apply('quota', self.path + '/quota', {'template': render(normalize(merged))}, reached,
                          method='PATCH' if default else 'POST')

    def host(self):
        actual = self.observation.get('state')
        expected = self.p.get('expected_state')
        if expected is None:
            if not isinstance(actual, str):
                raise ManifoldError('Host state is numeric; provide deployment-verified expected_state for the requested status')
            expected = self.p['status']
        return self.apply('host_status', self.path + '/status', {'status': self.p['status']},
                          lambda record: str(record.get('state')) == str(expected), method='POST')

    def migrate(self):
        self.poll(self.read, lambda record: classify(record) != 'transitional')
        destination = self.p['host_id']

        def reached(record):
            history = record.get('history_records') or []
            if not history:
                raise ManifoldError('VM history does not expose current placement')
            try:
                latest = max(history, key=lambda item: int(item['sequence_number']))
            except (KeyError, TypeError, ValueError):
                raise ManifoldError('VM history sequence numbers are not observable')
            return latest.get('host_id') == destination and classify(record) != 'transitional'
        if reached(self.observation):
            return self.result(completed=True)
        if classify(self.observation) != 'running':
            raise ManifoldError('Migration currently requires a running VM')
        if not self.p.get('live', True) and not self.p.get('allow_shutdown'):
            raise ManifoldError('Offline migration requires allow_shutdown: true')
        target = resource_records(self.client, 'host', destination, deadline=self.deadline)[0]
        if target.get('id') != destination:
            raise ManifoldError('Destination host read returned an unexpected ID')
        body = dict(host=destination, live_migrate=self.p.get('live', True), enforce_capacity=True,
                    migration_type='poweroff' if not self.p.get('live', True) else 'save')
        return self.apply('migrate', self.path + '/move', body, reached)

    def membership(self):
        group = self.p['group_id']

        def contains(record):
            if 'groups' not in record:
                raise ManifoldError('User response does not expose group membership')
            groups = record['groups'] or []
            if not isinstance(groups, list) or any(not isinstance(item, int) for item in groups):
                raise ManifoldError('User response does not expose a usable group membership list')
            return group in groups

        present = contains(self.observation)
        wanted = self.p.get('state', 'present') == 'present'
        if self.p.get('primary'):
            if not wanted:
                raise ManifoldError('primary requires state: present; choose another primary group instead')
            return self.apply('set_primary_group', self.path + '/group/' + str(group), None, lambda record: record.get('group_id') == group)
        if not wanted and self.observation.get('group_id') == group:
            raise ManifoldError('Cannot remove the primary group through secondary membership')
        if present == wanted:
            return self.result(completed=True)
        self.write('add_group' if wanted else 'remove_group', self.path + '/group/' + str(group), method='POST' if wanted else 'DELETE')
        if self.check or not self.p.get('wait', True):
            return self.result()
        self.poll(self.read, lambda record: contains(record) == wanted)
        return self.result(completed=True)

    def group_admin(self):
        user = self.p['user_id']

        def contains(record):
            admins = record.get('admins', False)
            if admins is None:
                admins = []
            if not isinstance(admins, list) or any(not isinstance(item, int) for item in admins):
                raise ManifoldError('Group response does not expose its administrators')
            return user in admins
        if self.p.get('state', 'present') == 'present':
            return self.apply('add_admin', self.path + '/admin', {'user': user}, contains)
        return self.apply('remove_admin', self.path + '/admin/' + str(user), None, lambda record: not contains(record), method='DELETE')

    def execute(self):
        self.read()
        handler = {'ownership': self.ownership, 'permissions': self.permissions, 'quota': self.quota,
                   'host': self.host, 'vm_migrate': self.migrate, 'user_group': self.membership, 'lock': self.lock,
                   'default_quota': self.quota, 'group_admin': self.group_admin}[self.kind]
        return handler()


class ACLOperation(Operation):
    def execute(self):
        path = '/v2/cloud/acl'
        desired = {key: self.p[key] for key in ('user', 'resource', 'rights')}
        if self.p.get('zone') is not None:
            desired['zone'] = self.p['zone']
        if any(isinstance(value, bool) or value < 0 or value >= 2 ** 63 for value in desired.values()):
            raise ManifoldError('ACL encoded fields must fit a nonnegative signed 64-bit integer')

        def read():
            payload = self.client.request(path, deadline=self.deadline)
            records = payload.get('acls') if isinstance(payload, dict) else None
            if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
                raise ManifoldError('Unexpected ACL list envelope')
            found = [item for item in records if all(item.get(key) == value for key, value in desired.items())]
            if len(found) > 1:
                raise ManifoldError('ACL tuple is ambiguous; remove duplicates explicitly')
            return found[0] if found else None

        record = read()
        wanted = self.p.get('state', 'present') == 'present'
        if (record is not None) == wanted:
            self.identifier = record['id'] if record else None
            return self.result(completed=True)
        if wanted:
            response = self.write('create_acl', path, desired, method='POST')
            if isinstance(response, dict):
                self.identifier = response.get('acl')
        else:
            self.identifier = record['id']
            self.write('delete_acl', path + '/' + str(self.identifier), method='DELETE')
        if self.check or not self.p.get('wait', True):
            return self.result()
        self.poll(read, lambda current: (current is not None) == wanted)
        if self.observation is not None:
            self.identifier = self.observation['id']
        return self.result(completed=True)
