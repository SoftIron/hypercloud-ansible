# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Day-2 VM, network address, and image snapshot operations observed through their parent records."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import Operation
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import resource_records, scoped
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import classify, failed
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import render


def usable_id(value, label):
    try:
        identifier = int(value)
    except (TypeError, ValueError):
        raise ManifoldError(label + ' has no usable ID')
    if isinstance(value, bool) or identifier < 0:
        raise ManifoldError(label + ' has no usable ID')
    return identifier


class ResourceReader(Operation):
    """Read one parent resource and verify its identity."""

    def read_resource(self, kind, identifier):
        record = resource_records(self.client, kind, identifier, deadline=self.deadline)[0]
        if record.get('id') != identifier:
            raise ManifoldError('Resource read returned an unexpected ID')
        return record

    def finish(self, read, ready):
        if self.check or not self.p.get('wait', True):
            return self.result()
        self.poll(read, ready)
        return self.result(completed=True)


class VMOperation(ResourceReader):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.vm = None
        self.root = '/v2/cloud/instance/' + str(params['vm_id'])

    def children(self, key):
        template = self.vm.get('template')
        if not isinstance(template, dict) or key not in template:
            raise ManifoldError('VM response does not expose ' + key)
        records = template[key] or []
        if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
            raise ManifoldError('Unexpected VM child collection')
        return records

    def settle(self):
        self.poll(self.read_vm, lambda vm: classify(vm) != 'transitional')


class DeployOperation(VMOperation):
    DEPLOYABLE = ('pending', 'hold', 'stopped', 'undeployed')

    def placement(self, vm):
        state, lcm = vm.get('state'), vm.get('lcm_state')
        # Pending is transitional for power management but is exactly what deployment expects.
        if isinstance(state, str) and state.lower() in self.DEPLOYABLE and str(lcm).lower() == 'init':
            return 'deployable'
        return classify(vm)

    def on_host(self, vm):
        history = vm.get('history_records') or []
        try:
            return max(history, key=lambda item: int(item['sequence_number'])).get('host_id') == self.p['host_id']
        except (KeyError, TypeError, ValueError):
            raise ManifoldError('VM history does not expose current placement')

    def execute(self):
        self.poll(self.read_vm, lambda vm: self.placement(vm) != 'transitional')
        current = self.placement(self.vm)
        if current == 'running':
            if self.on_host(self.vm):
                return self.result(completed=True)
            raise ManifoldError('VM is running on another host; use vm_migrate to move it')
        if current != 'deployable':
            raise ManifoldError('Deployment requires a pending, held, stopped, or undeployed VM')
        self.read_resource('host', self.p['host_id'])
        datastore = self.p.get('datastore_id')
        body = dict(host=self.p['host_id'], enforce=self.p.get('enforce_capacity', True),
                    datastore=-1 if datastore is None else datastore, template='')
        self.write('deploy', self.root + '/deploy', body)
        return self.finish(self.read_vm, lambda vm: classify(vm) == 'running' and self.on_host(vm))


class RecoverOperation(VMOperation):
    @staticmethod
    def condition(vm):
        """Return failed, in_progress, or stable."""
        state = vm.get('state')
        if failed(vm):
            return 'failed'
        if classify(vm) != 'transitional':
            return 'stable'
        if state.lower() in ('init', 'pending'):
            raise ManifoldError('VM is waiting for scheduling, not for a driver operation; recovery does not apply')
        return 'in_progress'

    def execute(self):
        operation = self.p['operation']
        condition = self.condition(self.read_vm())
        if condition == 'stable':
            return self.result(completed=True)
        if condition == 'in_progress' and not self.p.get('force'):
            raise ManifoldError('VM operation is still in progress; set force: true only after checking it is stuck')
        if condition == 'failed' and operation == 'failure':
            raise ManifoldError('VM operation has already failed; use retry or success')
        self.write('recover_' + operation, self.root + '/recover', {'operation': operation})
        reached = ('stable', 'failed') if operation == 'failure' else ('stable',)
        return self.finish(self.read_vm, lambda vm: self.condition(vm) in reached)


class DiskImageOperation(VMOperation):
    def execute(self):
        name = self.p['name']
        if not name.strip():
            raise ManifoldError('name must not be empty')
        self.settle()
        if not any(str(disk.get('disk_id')) == str(self.p['disk_id']) for disk in self.children('disk')):
            raise ManifoldError('Selected VM disk does not exist')
        existing = scoped(resource_records(self.client, 'image', deadline=self.deadline), name)
        if len(existing) > 1:
            raise ManifoldError('Image name is ambiguous; choose a unique name')
        if existing:
            self.identifier = usable_id(existing[0].get('id'), 'Existing image')
            return self.result(completed=True)
        body = {'name': name, 'image_type': self.p.get('image_type') or 'OS'}
        if self.p.get('snapshot_id') is not None:
            body['snapshot'] = self.p['snapshot_id']
        response = self.write('save_image', '{}/disk/{}/image'.format(self.root, self.p['disk_id']), body, method='POST')
        if self.check:
            return self.result()
        identifier = response.get('image') if isinstance(response, dict) else None
        if not isinstance(identifier, int) or isinstance(identifier, bool) or identifier < 0:
            raise ManifoldError('Image save accepted without a usable image ID; inspect images by name before retrying')
        self.identifier = identifier
        if not self.p.get('wait', True):
            return self.result()
        self.settle()

        def read():
            try:
                return self.read_resource('image', identifier)
            except ManifoldError as exc:
                if exc.status == 404:
                    return None
                raise
        self.poll(read, lambda image: image is not None)
        if self.observation.get('name') != name:
            raise ManifoldError('Image save response refers to an unexpected image name')
        return self.result(completed=True)


class NetworkOperation(ResourceReader):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.root = '/v2/cloud/network/' + str(params['network_id'])

    def read(self):
        return self.read_resource('network', self.p['network_id'])

    @staticmethod
    def ranges(network):
        if 'arpool' not in network:
            raise ManifoldError('Network response does not expose address ranges')
        records = network['arpool'] or []
        if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
            raise ManifoldError('Unexpected network address range collection')
        return records


class AddressRangeOperation(NetworkOperation):
    FIELDS = {'type': 'TYPE', 'ip': 'IP', 'mac': 'MAC', 'global_prefix': 'GLOBAL_PREFIX', 'ula_prefix': 'ULA_PREFIX'}

    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.identifier = params.get('ar_id')
        if self.identifier is None and not (params.get('ip') or params.get('mac')):
            raise ManifoldError('Specify ar_id, or the first ip or mac of the address range')
        if params.get('size') is not None and params['size'] <= 0:
            raise ManifoldError('size must be positive')

    @staticmethod
    def same(record, key, value):
        return str(record.get(key) or '').lower() == str(value).lower()

    def selected(self, network):
        if self.identifier is not None:
            found = [item for item in self.ranges(network) if str(item.get('arid')) == str(self.identifier)]
        else:
            key = 'ip' if self.p.get('ip') else 'mac'
            found = [item for item in self.ranges(network) if self.same(item, key, self.p[key])]
        if len(found) > 1:
            raise ManifoldError('Address range selector is ambiguous; specify ar_id')
        if not found:
            return None
        self.identifier = usable_id(found[0].get('arid'), 'Address range')
        return found[0]

    def converged(self, network):
        item = self.selected(network)
        return item is not None and (self.p.get('size') is None or str(item.get('size')) == str(self.p['size']))

    def execute(self):
        path = self.root + '/address-range'
        item = self.selected(self.read())
        if self.p.get('state', 'present') == 'absent':
            if item is None:
                return self.result(completed=True)
            path += '/' + str(self.identifier)
            if str(item.get('parent_network_arid') or '-1') != '-1':
                # Ranges reserved from a parent network are returned through their own route.
                self.write('free', path + '/free', method='DELETE')
            else:
                self.write('delete', path + ('?force=true' if self.p.get('force') else ''), method='DELETE')
            return self.finish(self.read, lambda network: self.selected(network) is None)
        supplied = {key: self.p[key] for key in self.FIELDS if self.p.get(key) is not None}
        if item is None:
            if self.p.get('ar_id') is not None:
                raise ManifoldError('Explicit ar_id is missing; the platform allocates address range IDs')
            if self.p.get('type') is None or self.p.get('size') is None:
                raise ManifoldError('Address range creation requires type and size')
            fields = {self.FIELDS[key]: value for key, value in supplied.items()}
            fields.update(TYPE=self.p['type'].upper(), SIZE=str(self.p['size']))
            self.write('create', path, {'template': render({'AR': fields})}, method='POST')
        else:
            changed = [key for key, value in supplied.items() if not self.same(item, key, value)]
            if changed:
                raise ManifoldError('Address range replacement is unsupported; differing fields: ' + ', '.join(sorted(changed)))
            if self.converged({'arpool': [item]}):
                return self.result(completed=True)
            self.write('resize', path, {'template': render({'AR': {'AR_ID': str(self.identifier), 'SIZE': str(self.p['size'])}})})
        return self.finish(self.read, self.converged)


class LeaseOperation(NetworkOperation):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.identifier = params['network_id']
        if bool(params.get('ip')) == bool(params.get('mac')):
            raise ManifoldError('Specify exactly one of ip or mac')
        self.key = 'ip' if params.get('ip') else 'mac'

    def status(self, network):
        """Return free, held, or used."""
        found = []
        for item in self.ranges(network):
            leases = item.get('leases') or []
            if not isinstance(leases, list) or any(not isinstance(lease, dict) for lease in leases):
                raise ManifoldError('Unexpected network lease collection')
            found.extend(lease for lease in leases if str(lease.get(self.key) or '').lower() == self.p[self.key].lower())
        if not found:
            return 'free'
        return 'held' if all(str(lease.get('instance')) == '-1' for lease in found) else 'used'

    def execute(self):
        wanted = 'held' if self.p.get('state', 'held') == 'held' else 'free'
        current = self.status(self.read())
        if current == wanted:
            return self.result(completed=True)
        if current == 'used':
            raise ManifoldError('Address is leased to a VM, router, or reservation; it cannot be held or released here')
        action = 'hold' if wanted == 'held' else 'release'
        body = {'template': render({'LEASES': {self.key.upper(): self.p[self.key]}})}
        self.write(action, self.root + '/' + action, body)
        return self.finish(self.read, lambda network: self.status(network) == wanted)


class ImageSnapshotOperation(ResourceReader):
    def __init__(self, client, params, check_mode=False):
        super().__init__(client, params, check_mode)
        self.identifier = params['snapshot_id']
        if params['state'] != 'absent' and params.get('wait', True):
            raise ManifoldError('Snapshot restore/flatten completion is not proven by v2 state; explicitly use wait: false')

    def read(self):
        return self.read_resource('image', self.p['image_id'])

    def exists(self, image):
        snapshots = image.get('snapshots')
        if not isinstance(snapshots, dict) or 'snapshot' not in snapshots:
            raise ManifoldError('Image response does not expose snapshots')
        return any(str(item.get('id')) == str(self.identifier) for item in snapshots['snapshot'] or [])

    def execute(self):
        state = self.p['state']
        path = '/v2/cloud/image/{}/snapshot/{}'.format(self.p['image_id'], self.identifier)
        exists = self.exists(self.read())
        if state == 'absent':
            if not exists:
                return self.result(completed=True)
            self.write('delete', path, method='DELETE')
            return self.finish(self.read, lambda image: not self.exists(image))
        if not exists:
            raise ManifoldError('Snapshot does not exist')
        action = {'restored': 'revert', 'flattened': 'flatten'}[state]
        self.write(action, path + '/' + action)
        return self.result()


OPERATIONS = {
    'vm_deploy': DeployOperation, 'vm_recover': RecoverOperation,
    'vm_disk_image': DiskImageOperation, 'network_address_range': AddressRangeOperation,
    'network_lease': LeaseOperation, 'image_snapshot': ImageSnapshotOperation,
}
