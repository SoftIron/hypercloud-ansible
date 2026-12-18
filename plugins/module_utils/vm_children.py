# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""VM attachments, snapshots, and schedules observed through VM records."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import Operation
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import classify
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import normalize, observed, matches, render


class ChildOperation(Operation):
    def __init__(self, client, params, kind, check_mode=False):
        super().__init__(client, params, check_mode)
        self.kind = kind
        self.identifier = params.get('item_id')
        self.vm = None
        self.root = '/v2/cloud/instance/' + str(params['vm_id'])
        self.fields = normalize(params.get('attributes') or {})
        if any(isinstance(value, (dict, list)) for value in self.fields.values()):
            raise ManifoldError('VM child attributes must be scalar')
        self.state = params.get('state', 'present')
        if self.state == 'restored' and params.get('wait', True):
            raise ManifoldError('Snapshot restore completion is not proven by v2 state; explicitly use wait: false')
        if kind == 'vm_disk':
            self.route, self.id_key = self.root + '/disk', 'disk_id'
            mapping = {'target': 'TARGET', 'image_id': 'IMAGE_ID', 'size': 'SIZE', 'persistent': 'PERSISTENT'}
        elif kind == 'vm_nic':
            self.route, self.id_key = self.root + '/nic', 'id'
            mapping = {'mac': 'MAC', 'network_id': 'NETWORK_ID'}
        elif kind == 'vm_snapshot':
            self.route, self.id_key = self.root + '/snapshot', 'snapshot_id'
            mapping = {'name': 'NAME'}
        elif kind == 'vm_disk_snapshot':
            self.route, self.id_key = self.root + '/disk/{}/snapshot'.format(params['disk_id']), 'id'
            mapping = {'name': 'NAME'}
        else:
            self.route, self.id_key = self.root + '/schedule', 'ID'
            mapping = {'action': 'ACTION', 'time': 'TIME', 'repeat': 'REPEAT', 'args': 'ARGS'}
        for argument, attribute in mapping.items():
            if params.get(argument) is not None:
                if attribute in self.fields:
                    raise ManifoldError('Do not duplicate explicit options in attributes')
                self.fields[attribute] = normalize(params[argument])
        if kind in ('vm_disk', 'vm_nic') and set(self.fields) & {'DISK_ID', 'NIC_ID', 'ID'}:
            raise ManifoldError('Use item_id to select existing attachments; ID allocation belongs to the platform')
        if kind == 'vm_disk' and params.get('size') is not None and params['size'] <= 0:
            raise ManifoldError('size must be positive MiB')
        if kind == 'vm_schedule' and params.get('time') is not None and params['time'] <= 0:
            raise ManifoldError('time must be a positive absolute Unix timestamp')
        if kind == 'vm_schedule' and params.get('repeat') is not None and params['repeat'] < 0:
            raise ManifoldError('repeat must be nonnegative')
        self.groups = []
        if kind == 'vm_nic' and params.get('security_groups') is not None:
            if any(isinstance(group, bool) or group < 0 for group in params['security_groups']):
                raise ManifoldError('security_groups must be nonnegative security group IDs')
            self.groups = list(dict.fromkeys(params['security_groups']))
        selector = {'vm_disk': 'TARGET', 'vm_nic': 'MAC', 'vm_snapshot': 'NAME', 'vm_disk_snapshot': 'NAME'}.get(kind)
        if self.identifier is None and selector is not None and not self.fields.get(selector):
            raise ManifoldError('Specify item_id or the stable selector ' + selector.lower())
        if self.identifier is None and kind == 'vm_schedule' and not all(key in self.fields for key in ('ACTION', 'TIME')):
            raise ManifoldError('Schedule creation/lookup requires action and absolute time, or item_id')

    def read_vm(self):
        vm = self.client.vms(self.p['vm_id'], deadline=self.deadline)[0]
        if vm.get('id') != self.p['vm_id']:
            raise ManifoldError('VM read returned an unexpected ID')
        self.vm = vm
        return vm

    def records(self):
        vm = self.vm
        template = vm.get('template', {})
        if not isinstance(template, dict):
            raise ManifoldError('VM template is not a dictionary')
        if self.kind == 'vm_disk_snapshot':
            disks = template.get('disk') or []
            if not any(str(disk.get('disk_id')) == str(self.p['disk_id']) for disk in disks):
                raise ManifoldError('Selected VM disk does not exist')
            if 'snapshots' not in vm:
                raise ManifoldError('VM response does not expose disk snapshots')
            groups = vm['snapshots'] or []
            group = [item for item in groups if str(item.get('disk_id')) == str(self.p['disk_id'])]
            records = (group[0].get('snapshot') or []) if group else []
        else:
            key = {'vm_disk': 'disk', 'vm_nic': 'nic', 'vm_snapshot': 'snapshot', 'vm_schedule': 'sched_action'}[self.kind]
            if key not in template:
                raise ManifoldError('VM response does not expose ' + key)
            records = template[key] or []
        if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
            raise ManifoldError('Unexpected VM child collection')
        return records

    def selected(self):
        records = self.records()
        if self.identifier is not None:
            found = [item for item in records if str(item.get(self.id_key, item.get(self.id_key.lower()))) == str(self.identifier)]
        elif self.kind == 'vm_schedule':
            found = [item for item in records if matches(observed(item), {key: self.fields[key] for key in ('ACTION', 'TIME')})]
        else:
            key = {'vm_disk': 'TARGET', 'vm_nic': 'MAC', 'vm_snapshot': 'NAME', 'vm_disk_snapshot': 'NAME'}[self.kind]

            def same_selector(item):
                actual, desired = str(observed(item).get(key, '')), self.fields[key]
                return actual.lower() == desired.lower() if key == 'MAC' else actual == desired
            found = [item for item in records if same_selector(item)]
        if len(found) > 1:
            raise ManifoldError('Child selector is ambiguous; specify item_id')
        if found:
            identifier = found[0].get(self.id_key, found[0].get(self.id_key.lower()))
            try:
                identifier = int(identifier)
            except (TypeError, ValueError):
                raise ManifoldError('Child has no usable ID')
            if identifier < 0:
                raise ManifoldError('Child ID must be nonnegative')
            self.identifier = identifier
            return found[0]
        return None

    def settle(self):
        self.poll(self.read_vm, lambda vm: classify(vm) != 'transitional')

    @staticmethod
    def attached_groups(item):
        raw = str(observed(item).get('SECURITY_GROUPS', '')).replace(' ', '')
        return {int(part) for part in raw.split(',') if part.isdigit()}

    def converged(self, vm):
        if classify(vm) == 'transitional':
            return False
        item = self.selected()
        if self.state == 'absent':
            return item is None
        if item is None:
            return False
        desired = dict(self.fields)
        if self.kind == 'vm_nic':
            mac = desired.pop('MAC', None)
            if mac is not None and str(item.get('mac', '')).lower() != mac.lower():
                return False
            if not set(self.groups) <= self.attached_groups(item):
                return False
        return matches(observed(item), desired)

    def execute(self):
        try:
            self.settle()
        except ManifoldError as exc:
            if exc.status == 404 and self.state == 'absent':
                return self.result(completed=True)
            raise
        item = self.selected()
        if self.state == 'absent':
            if item is None:
                return self.result(completed=True)
            self.write('detach' if self.kind in ('vm_disk', 'vm_nic') else 'delete', self.route + '/' + str(self.identifier), method='DELETE')
        elif self.state == 'restored':
            if item is None:
                raise ManifoldError('Snapshot does not exist')
            self.write('restore', self.route + '/{}/revert'.format(self.identifier))
            return self.result()
        elif item is None:
            if self.p.get('item_id') is not None:
                raise ManifoldError('Explicit item_id is missing; do not allocate a replacement')
            if self.kind == 'vm_disk':
                if not any(key in self.fields for key in ('IMAGE_ID', 'SIZE')):
                    raise ManifoldError('Disk attachment requires image_id or size')
                body = {'disk': render(self.fields)}
            elif self.kind == 'vm_nic':
                if 'NETWORK_ID' not in self.fields:
                    raise ManifoldError('NIC attachment requires network_id')
                fields = dict(self.fields)
                if self.groups:
                    fields['SECURITY_GROUPS'] = ','.join(str(group) for group in self.groups)
                body = {'nic': render(fields)}
            elif self.kind == 'vm_snapshot':
                body = {'snapshot': self.fields['NAME']}
            elif self.kind == 'vm_disk_snapshot':
                body = {'description': self.fields['NAME']}
            else:
                body = {'template': render({'SCHED_ACTION': self.fields})}
            self.write('attach' if self.kind in ('vm_disk', 'vm_nic') else 'create', self.route, body, method='POST')
        else:
            tree = observed(item)
            if self.kind == 'vm_disk' and 'SIZE' in self.fields:
                remaining = {key: value for key, value in self.fields.items() if key != 'SIZE'}
                if not matches(tree, remaining):
                    raise ManifoldError('Disk identity/persistence changes require explicit detach and attach')
                try:
                    current, target = int(tree['SIZE']), int(self.fields['SIZE'])
                except (KeyError, ValueError):
                    raise ManifoldError('Disk size is not observable')
                if target < current:
                    raise ManifoldError('Disk shrinking is unsupported')
                if target > current:
                    self.write('resize', self.route + '/{}/size'.format(self.identifier), {'size': target})
            elif self.kind == 'vm_schedule' and not matches(tree, self.fields):
                allowed = {'ACTION', 'TIME', 'REPEAT', 'ARGS', 'DAYS', 'END_TYPE', 'END_VALUE', 'WARNING'}
                merged = {key: value for key, value in tree.items() if key in allowed}
                merged.update(self.fields)
                self.write('update', self.route, {'action': self.identifier, 'template': render({'SCHED_ACTION': merged})})
            else:
                desired = dict(self.fields)
                if self.kind == 'vm_nic':
                    mac = desired.pop('MAC', None)
                    if mac is not None and str(item.get('mac', '')).lower() != mac.lower():
                        raise ManifoldError('Changing an existing NIC MAC requires explicit detach and attach')
                if not matches(tree, desired):
                    raise ManifoldError('Existing child configuration differs; implicit replacement is unsupported')
                if self.kind == 'vm_nic':
                    # Additive only: the removal endpoint takes no group ID, so groups are never detached.
                    for group in self.groups:
                        if group not in self.attached_groups(item):
                            self.write('security_group', '{}/{}/security-group/{}'.format(self.route, self.identifier, group), method='POST')
        if not self.actions:
            return self.result(completed=True)
        if self.check or not self.p.get('wait', True):
            return self.result()
        self.poll(self.read_vm, self.converged)
        return self.result(completed=True)
