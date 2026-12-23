# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared Phase 4 mutation accounting and bounded observation."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.masking import leaves, maskable
from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import Deadline, WaitTimeout


class OperationError(ManifoldError):
    def __init__(self, message, result):
        super().__init__(message, changed=result['changed'])
        self.result = result


class Operation:
    def __init__(self, client, params, check_mode=False):
        self.client, self.p, self.check = client, params, check_mode
        budget = Deadline(params.get('wait_timeout', 300), params.get('poll_interval', 2))
        self.deadline = budget if params.get('wait', True) and not check_mode else None
        self.actions = []
        self.submitted = False
        self.attempted = False
        self.unknown = False
        self.identifier = params.get('resource_id')
        self.pending = None
        self.observation = None
        for key, value in params.items():
            if key.endswith('_id') and isinstance(value, int) and value < 0:
                raise ManifoldError(key + ' must be nonnegative')
        if params.get('target_password'):
            self.client.remember_secret(params['target_password'])
        for value in leaves([params.get('attributes'), params.get('args')]):
            if maskable(value):
                self.client.remember_secret(value)

    def result(self, completed=False):
        result = dict(changed=self.submitted or self.unknown or (self.check and bool(self.actions)),
                      resource_id=self.identifier, actions=list(self.actions), submitted=self.submitted,
                      mutation_attempted=self.attempted, outcome_unknown=self.unknown, completed=completed)
        if self.p.get('vm_id') is not None:
            result['vm_id'] = self.p['vm_id']
        vm = getattr(self, 'vm', None)
        if vm is None and getattr(self, 'target', None) == 'vm':
            vm = self.observation
        if isinstance(vm, dict):
            result.update(last_state=vm.get('state'), last_lcm_state=vm.get('lcm_state'))
        return result

    def write(self, label, path, body=None, method='PATCH'):
        if self.check:
            self.actions.append(label)
            return None
        self.pending = label
        self.attempted = True
        try:
            response = self.client.request(path, method=method, body=body, deadline=self.deadline)
        except ManifoldError as exc:
            if exc.changed:
                self.submitted = True
                self.actions.append(label)
            elif not isinstance(exc, WaitTimeout) and (exc.status is None or exc.status == -1 or exc.status >= 500):
                self.unknown = True
            raise
        self.submitted = True
        self.actions.append(label)
        self.pending = None
        return response

    def read_vm(self):
        vm = self.client.vms(self.p['vm_id'], deadline=self.deadline)[0]
        if vm.get('id') != self.p['vm_id']:
            raise ManifoldError('VM read returned an unexpected ID')
        self.vm = vm
        return vm

    def poll(self, read, ready):
        while True:
            self.observation = read()
            if self.deadline:
                self.deadline.remaining()
            if ready(self.observation):
                return
            if not self.deadline:
                raise ManifoldError('Observation is transitional or not converged; enable wait or retry after completion')
            self.deadline.pause()

    def run(self):
        try:
            return self.execute()
        except ManifoldError as exc:
            result = self.result()
            result['pending_action'] = self.pending
            if exc.status is not None:
                result['status'] = exc.status
            message = str(exc)
            if self.unknown:
                message += ' Inspect current state before retrying; this mutation was not replayed.'
            raise OperationError(message, result) from exc

    def execute(self):
        raise NotImplementedError
