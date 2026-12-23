# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Template-based VM reconciliation with explicit disruption and disk policies."""
import math

from ansible_collections.hypercloud.ansible.plugins.module_utils.child_plan import plan as plan_children
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.masking import maskable
from ansible_collections.hypercloud.ansible.plugins.module_utils.reconcile import desired_fields, differences, redacted, render, summary
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import in_scope, resource_records, unique_vm
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import classify, failed, reported_error
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import matches, observed, render as render_vectors
from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import Deadline, WaitTimeout


class ProvisionError(ManifoldError):
    def __init__(self, message, result):
        super().__init__(message, changed=result['changed'])
        self.result = result


class VMOperation:
    def __init__(self, client, params, check_mode=False, diff=False):
        self.client, self.params, self.check_mode, self.show_diff = client, params, check_mode, diff
        self.vm = None
        self.vm_id = params.get('vm_id')
        self.actions = []
        self.submitted = False
        self.outcome_unknown = False
        self.mutation_attempted = False
        self.pending_action = None
        self.before = {}
        self.after = {}
        self._validate()
        budget = Deadline(params.get('wait_timeout', 300), params.get('poll_interval', 2))
        self.deadline = budget if params.get('wait', True) and not check_mode else None
        self.desired = desired_fields(params) if params['state'] == 'present' else {}
        self.nics = self._nics(params.get('nics'))
        self.disks = self._disks(params.get('disks'))
        self.vm_group = self._vm_group(params.get('vm_group'))
        for group in ('context', 'metadata'):
            for value in self.desired.get(group, {}).values():
                if maskable(value):
                    client.remember_secret(value)

    def _validate(self):
        p = self.params
        for key in ('vm_id', 'template_id', 'user_id', 'group_id'):
            if p.get(key) is not None and p[key] < 0:
                raise ManifoldError(key + ' must be nonnegative')
        if self.vm_id is None and not p.get('name'):
            raise ManifoldError('Specify vm_id or name')
        if p.get('name') is not None and (not p['name'].strip() or any(ord(char) < 32 for char in p['name'])):
            raise ManifoldError('name must be nonempty and contain no control characters')
        for key in ('cpu', 'vcpu', 'memory'):
            if p.get(key) is not None and (not math.isfinite(p[key]) or p[key] <= 0):
                raise ManifoldError(key + ' must be finite and positive')
        if p.get('force', False) and p['state'] != 'absent':
            raise ManifoldError('force is supported only with state: absent')
        if p['state'] == 'absent' and (p.get('nics') or p.get('disks') or p.get('vm_group')):
            raise ManifoldError('nics, disks, and vm_group are supported only with state: present')

    @staticmethod
    def _nics(items):
        result = []
        for item in items or []:
            network = item.get('network_id')
            if network is None or network < 0:
                raise ManifoldError('Each NIC requires a nonnegative network_id')
            nic = dict(NETWORK_ID=str(network))
            groups = item.get('security_groups')
            if groups is not None:
                if any(isinstance(g, bool) or g < 0 for g in groups):
                    raise ManifoldError('security_groups must be nonnegative security group IDs')
                # De-duplicate while preserving the caller's order.
                nic['SECURITY_GROUPS'] = ','.join(str(g) for g in dict.fromkeys(groups))
            for key in ('ip', 'mac', 'model', 'method'):
                if item.get(key) is not None:
                    if not str(item[key]).strip() or any(ord(char) < 32 for char in str(item[key])):
                        raise ManifoldError('NIC ' + key + ' must be nonempty and contain no control characters')
                    nic[key.upper()] = str(item[key])
            result.append(nic)
        return result

    @staticmethod
    def _vm_group(item):
        if not item:
            return []
        if item.get('group_id') is None or item['group_id'] < 0:
            raise ManifoldError('vm_group.group_id must be a nonnegative VM group ID')
        group = dict(VMGROUP_ID=str(item['group_id']))
        if item.get('role') is not None:
            if not item['role'].strip() or any(ord(char) < 32 for char in item['role']):
                raise ManifoldError('vm_group.role must be nonempty and contain no control characters')
            group['ROLE'] = item['role']
        return [group]

    @staticmethod
    def _disks(items):
        result = []
        for item in items or []:
            image, size = item.get('image_id'), item.get('size')
            if image is None and size is None:
                raise ManifoldError('Each disk requires image_id, size, or both')
            if image is not None and image < 0:
                raise ManifoldError('Disk image_id must be nonnegative')
            if size is not None and size <= 0:
                raise ManifoldError('Disk size must be positive MiB')
            disk = {}
            if image is not None:
                disk['IMAGE_ID'] = str(image)
            if size is not None:
                disk['SIZE'] = str(size)
            if item.get('target') is not None:
                if not str(item['target']).strip() or any(ord(char) < 32 for char in str(item['target'])):
                    raise ManifoldError('Disk target must be nonempty and contain no control characters')
                disk['TARGET'] = item['target']
            if item.get('persistent') is not None:
                disk['PERSISTENT'] = 'YES' if item['persistent'] else 'NO'
            result.append(disk)
        return result

    def _child_steps(self, vm):
        if not self.params.get('reconcile_children') or not (self.nics or self.disks):
            return []
        template = vm.get('template', {})
        if not isinstance(template, dict):
            raise ManifoldError('Expected an API VM template dictionary')
        return plan_children(self.vm_id, template, self.nics, self.disks)

    def _verify_children(self, template, devices=True):
        for key in ('vmgroup', 'instance_group'):
            records = template.get(key)
            if self.vm_group and isinstance(records, list) and records and all(isinstance(r, dict) for r in records):
                if not any(matches(observed(r), self.vm_group[0]) for r in records):
                    raise ManifoldError('vm_group is creation-only; the existing VM belongs to a different group or role')
        # NIC/DISK overrides apply only at instantiation. Compare observable fields
        # on later runs so drift is reported rather than silently ignored.
        for label, key, wanted in (('nics', 'nic', self.nics), ('disks', 'disk', self.disks)):
            if not wanted or not devices:
                continue
            records = template.get(key) or []
            if isinstance(records, dict):
                records = [records]
            if not isinstance(records, list) or len(records) != len(wanted):
                raise ManifoldError(label + ' are creation-only; the existing VM has a different number of them')
            for want, record in zip(wanted, records):
                actual = observed(record) if isinstance(record, dict) else {}
                comparable = {k: v for k, v in want.items() if k in actual}
                if comparable.get('SECURITY_GROUPS') is not None:
                    comparable['SECURITY_GROUPS'] = sorted(comparable['SECURITY_GROUPS'].split(','))
                    actual['SECURITY_GROUPS'] = sorted(str(actual['SECURITY_GROUPS']).replace(' ', '').split(','))
                if not matches(actual, comparable):
                    raise ManifoldError(label + ' are creation-only; use vm_nic or vm_disk to change an existing VM')

    def result(self, completed=False, predicted=False):
        result = dict(changed=self.submitted or self.outcome_unknown or predicted,
                      vm_id=self.vm_id, vm=summary(self.vm), actions=list(self.actions),
                      submitted=self.submitted, mutation_attempted=self.mutation_attempted,
                      outcome_unknown=self.outcome_unknown, completed=completed)
        if self.show_diff:
            before, after = redacted(self.before), redacted(self.after)
            for group in ('metadata', 'context'):
                for key in self.after.get(group, {}):
                    if self.before.get(group, {}).get(key) != self.after[group][key]:
                        after[group][key] = '[REDACTED: changed]'
            result['diff'] = dict(before=before, after=after)
        return result

    def _read(self, identifier, missing=False):
        try:
            vm = self.client.vms(identifier, deadline=self.deadline)[0]
        except ManifoldError as exc:
            if exc.status == 404 and missing:
                if self.deadline:
                    self.deadline.remaining()
                return None
            raise
        if vm.get('id') != identifier:
            raise ManifoldError('Manifold returned an unexpected VM ID')
        self.vm = vm
        if self.deadline:
            self.deadline.remaining()
        return vm

    def _lookup(self):
        p = self.params
        if self.vm_id is not None:
            vm = self._read(self.vm_id, missing=True)
            if vm is not None and not in_scope(vm, p.get('user_id'), p.get('group_id')):
                raise ManifoldError('Selected VM ID does not belong to the requested owner/group scope')
            if vm is None and p['state'] == 'present':
                raise ManifoldError('Explicit vm_id does not exist; create using name and template_id')
            return vm
        candidate = unique_vm(self.client.vms(deadline=self.deadline), p['name'], p.get('user_id'), p.get('group_id'))
        if candidate is None:
            return None
        identifier = candidate.get('id')
        if not isinstance(identifier, int) or isinstance(identifier, bool) or identifier < 0:
            raise ManifoldError('Matched VM has no usable ID')
        self.vm_id = identifier
        vm = self._read(identifier)
        if vm.get('name') != p['name'] or not in_scope(vm, p.get('user_id'), p.get('group_id')):
            raise ManifoldError('VM identity changed during lookup; retry using an explicit ID')
        return vm

    def _mutate(self, action, path, body, method='PATCH'):
        self.pending_action = action
        self.mutation_attempted = True
        try:
            response = self.client.request(path, method=method, body=body, deadline=self.deadline)
        except ManifoldError as exc:
            if exc.changed:
                self.submitted = True
                self.actions.append(action)
            elif not isinstance(exc, WaitTimeout) and (exc.status is None or exc.status == -1 or exc.status >= 500):
                self.outcome_unknown = True
            raise
        self.submitted = True
        self.actions.append(action)
        self.pending_action = None
        return response

    def _action(self, action):
        return self._mutate(action, '/v2/cloud/instance/{}/action'.format(self.vm_id), {'action': action})

    def _stable(self):
        current = classify(self.vm)
        while current == 'transitional':
            if not self.deadline:
                raise ManifoldError('VM is transitional; enable waiting or retry after it settles')
            self.deadline.pause()
            self._read(self.vm_id)
            current = classify(self.vm)
        return current

    def _wait_until(self, predicate, missing=False, tolerate_failed=False):
        while True:
            vm = self._read(self.vm_id, missing=missing)
            if predicate(vm):
                return
            # A failed VM keeps reporting its failure until the accepted deletion takes effect.
            if vm is not None and not (tolerate_failed and failed(vm)):
                classify(vm)
            self.deadline.pause()

    def _create(self):
        p = self.params
        if p.get('template_id') is None:
            raise ManifoldError('template_id is required to create a VM')
        if p.get('user_id') is not None or p.get('group_id') is not None:
            raise ManifoldError('Owner/group filters select existing VMs; creation uses the authenticated owner. Omit filters when creating')
        resource_records(self.client, 'template', p['template_id'], deadline=self.deadline)
        data = {key.upper(): value for key, value in self.desired.items() if key in ('cpu', 'vcpu', 'memory')}
        data.update(self.desired.get('metadata', {}))
        if 'context' in self.desired:
            data['CONTEXT'] = self.desired['context']
        self.before = dict(exists=False)
        self.after = dict(exists=True, **self.desired)
        # Supplying NIC/DISK replaces the template's whole list of that kind.
        rendered = render(data)
        vectors = {key: value for key, value in (('NIC', self.nics), ('DISK', self.disks), ('VMGROUP', self.vm_group)) if value}
        if vectors:
            rendered = '\n'.join(part for part in (rendered, render_vectors(vectors)) if part)
            self.after.update({dict(NIC='nics', DISK='disks', VMGROUP='vm_group')[key]: value for key, value in vectors.items()})
        if self.check_mode:
            self.actions = ['create']
            return self.result(predicted=True)
        response = self._mutate('create', '/v2/cloud/template/{}/instantiate'.format(p['template_id']), dict(
            name=p['name'], data=rendered, hold=p.get('hold', False), disk_copy=p.get('disk_copy', False),
        ))
        # The pinned deprecated v2 binding calls the returned VM ID "template";
        # current bindings use "instance". Verify identity before subsequent writes.
        identifiers = [response[key] for key in ('instance', 'template') if isinstance(response, dict) and key in response]
        if (not identifiers or any(not isinstance(item, int) or isinstance(item, bool) or item < 0 for item in identifiers)
                or len(set(identifiers)) != 1):
            raise ManifoldError('Creation was accepted but no unambiguous VM ID was returned; inspect by name before retrying')
        self.vm_id = identifiers[0]
        if not self.params.get('wait', True):
            return self.result()

        def ready(vm):
            if vm is None:
                return False
            if vm.get('name') != p['name']:
                raise ManifoldError('Creation response ID refers to an unexpected VM name; refusing further actions')
            current = classify(vm)
            return current != 'transitional' and (not p.get('hold') or current == 'hold') and not differences(vm, self.desired)[1]

        self._wait_until(ready, missing=True)
        return self.result(completed=True)

    def _delete(self):
        if self.vm is None or str(self.vm.get('state', '')).lower() == 'done':
            self.vm = None
            return self.result(completed=True)
        # Existing cleanup may already be terminating this VM: observe without replay.
        if failed(self.vm) and not self.params.get('force'):
            raise ManifoldError('VM is in a failure state; set force: true to delete it, or use vm_recover.' + reported_error(self.vm))
        while not failed(self.vm) and classify(self.vm) == 'transitional':
            if not self.deadline:
                raise ManifoldError('VM is transitional; enable waiting before deletion')
            self.deadline.pause()
            vm = self._read(self.vm_id, missing=True)
            if vm is None or str(vm.get('state', '')).lower() == 'done':
                self.vm = None
                return self.result(completed=True)
        if self.params.get('disk_policy', 'preserve_persistent') == 'preserve_persistent':
            template = self.vm.get('template', {})
            disks = template.get('disk') if isinstance(template, dict) else None
            if not isinstance(disks, list) or any(not isinstance(disk, dict) or disk.get('persistent') not in (True, 'YES', 'yes') for disk in disks):
                raise ManifoldError('Deletion would discard nonpersistent or unclassified disks; explicitly use disk_policy: discard_nonpersistent')
        self.before, self.after = dict(exists=True, vm_id=self.vm_id), dict(exists=False)
        # Reaching this point with a failed VM requires force; ordinary termination does not apply to it.
        broken = failed(self.vm)
        action = 'recover_delete' if broken else 'terminate-hard' if self.params.get('force') else 'terminate'
        if self.check_mode:
            self.actions = [action]
            return self.result(predicted=True)
        if broken:
            self._mutate(action, '/v2/cloud/instance/{}/recover'.format(self.vm_id), {'operation': 'delete'})
        else:
            self._action(action)
        if not self.params.get('wait', True):
            return self.result()
        self._wait_until(lambda vm: vm is None or str(vm.get('state', '')).lower() == 'done', missing=True, tolerate_failed=broken)
        self.vm = None
        return self.result(completed=True)

    def _update(self):
        p = self.params
        current_state = self._stable()
        template = self.vm.get('template', {})
        if not isinstance(template, dict):
            raise ManifoldError('Expected an API VM template dictionary')
        origin = template.get('template_id')
        if p.get('template_id') is not None and str(origin) != str(p['template_id']):
            raise ManifoldError('Existing VM template origin differs or is unavailable; automatic recreation is not supported')
        children = self._child_steps(self.vm)
        self._verify_children(template, devices=not self.params.get('reconcile_children'))
        current, changes = differences(self.vm, self.desired)
        if 'context' in changes:
            raise ManifoldError('context, user_data, and SSH keys are creation-only; in-place contextualization changes are not supported')
        resize = {key.upper(): changes[key] for key in ('cpu', 'vcpu', 'memory') if key in changes}
        restart = bool(resize and current_state == 'running')
        if restart and (not p.get('allow_shutdown') or not p.get('wait', True)):
            raise ManifoldError('Resizing a running VM requires allow_shutdown: true and wait: true')
        if resize and current_state not in ('running', 'off', 'undeployed'):
            raise ManifoldError('Resize requires an off or undeployed VM; a running VM can opt into shutdown')
        self.before, self.after = current, self.desired
        if children:
            self.after = dict(self.desired, nics=self.nics, disks=self.disks)
        if not changes and not children:
            return self.result(completed=True)
        planned = (['poweroff'] if restart else []) + (['resize'] if resize else [])
        planned += (['metadata'] if 'metadata' in changes else []) + (['rename'] if 'name' in changes else [])
        planned += [step['action'] for step in children]
        planned += ['resume'] if restart else []
        if self.check_mode:
            self.actions = planned
            return self.result(predicted=True)
        if restart:
            self._action('poweroff')
            self._wait_until(lambda vm: vm is not None and classify(vm) == 'off')
        if resize:
            self._mutate('resize', '/v2/cloud/instance/{}/size'.format(self.vm_id),
                         dict(template=render(resize), enforce_capacity=p.get('enforce_capacity', True)))
        if 'metadata' in changes:
            self._mutate('metadata', '/v2/cloud/instance/{}/template'.format(self.vm_id),
                         dict(template=render(changes['metadata']), merge=True))
        if 'name' in changes:
            self._mutate('rename', '/v2/cloud/instance/{}/name'.format(self.vm_id), {'name': changes['name']})
        for step in children:
            self._mutate(step['action'], step['path'], step['body'], method=step['method'])
        if not p.get('wait', True):
            return self.result()

        def settled(vm):
            return not differences(vm, self.desired)[1] and not self._child_steps(vm)

        self._wait_until(lambda vm: vm is not None and classify(vm) != 'transitional' and settled(vm))
        if restart:
            self._action('resume')
            self._wait_until(lambda vm: vm is not None and classify(vm) == 'running' and settled(vm))
        return self.result(completed=True)

    def run(self):
        try:
            self.vm = self._lookup()
            if self.params['state'] == 'absent':
                return self._delete()
            if self.vm is None:
                return self._create()
            return self._update()
        except ManifoldError as exc:
            result = self.result()
            result.update(last_state=self.vm.get('state') if self.vm else None,
                          last_lcm_state=self.vm.get('lcm_state') if self.vm else None, pending_action=self.pending_action)
            if exc.status is not None:
                result['status'] = exc.status
            message = str(exc)
            if self.outcome_unknown or (self.submitted and self.vm_id is None):
                message += ' Inspect the VM by name/ID before retrying; no mutation was replayed.'
            raise ProvisionError(message, result) from exc
