# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Reconcile one VM power state without replaying in-flight or uncertain actions."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.states import action_for, classify, reached
from ansible_collections.hypercloud.ansible.plugins.module_utils.wait import Deadline, WaitTimeout


class PowerError(ManifoldError):
    def __init__(self, message, result):
        super().__init__(message, changed=result['changed'])
        self.result = result


class PowerOperation:
    def __init__(self, client, vm_id, state, force=False, wait=True,
                 wait_timeout=300, poll_interval=2, check_mode=False):
        if vm_id < 0:
            raise ManifoldError('vm_id must be nonnegative')
        if force and state not in ('poweredoff', 'rebooted', 'undeployed'):
            raise ManifoldError('force is only supported for poweredoff, rebooted, and undeployed')
        # Validate timing even when check mode or wait=false bypasses polling.
        budget = Deadline(wait_timeout, poll_interval)
        if state == 'rebooted' and wait:
            raise ManifoldError('Reboot completion cannot be verified with the v2 state API; use wait: false')
        self.client, self.vm_id, self.state = client, vm_id, state
        self.force, self.wait, self.check_mode = force, wait, check_mode
        self.deadline = budget if wait and not check_mode else None
        self.vm = None
        self.action = None
        self.response = None
        self.submitted = False
        self.mutation_attempted = False
        self.outcome_unknown = False

    def result(self, completed=False, observation='current'):
        return dict(
            changed=self.submitted or self.outcome_unknown,
            vm_id=self.vm_id, vm=self.vm, action=self.action, response=self.response,
            submitted=self.submitted, mutation_attempted=self.mutation_attempted,
            outcome_unknown=self.outcome_unknown, completed=completed, vm_observation=observation,
        )

    def read(self):
        vm = self.client.vms(self.vm_id, deadline=self.deadline)[0]
        if vm.get('id') != self.vm_id:
            raise ManifoldError('Manifold returned a VM with an unexpected or missing ID')
        self.vm = vm
        if self.deadline is not None:
            self.deadline.remaining()
        return classify(vm)

    def run(self):
        try:
            current = self.read()
            # Let an existing operation settle, then decide whether we need a mutation.
            while current == 'transitional':
                if self.deadline is None:
                    raise ManifoldError('VM is in a transitional state; use wait: true or retry after it settles')
                self.deadline.pause()
                current = self.read()
            self.action = action_for(current, self.state, self.force)
            if self.action is None:
                return self.result(completed=True)
            if self.check_mode:
                result = self.result(observation='pre_action')
                result['changed'] = True
                return result
            self.mutation_attempted = True
            try:
                self.response = self.client.request(
                    '/v2/cloud/instance/{}/action'.format(self.vm_id),
                    method='PATCH', body={'action': self.action}, deadline=self.deadline,
                )
            except ManifoldError as exc:
                # Invalid JSON following HTTP success means the action was accepted.
                self.submitted = exc.changed
                self.outcome_unknown = not self.submitted and not isinstance(exc, WaitTimeout) and (
                    exc.status is None or exc.status == -1 or exc.status >= 500
                )
                raise
            self.submitted = True
            if not self.wait:
                return self.result(observation='pre_action')
            # Read immediately: fast completions need not pass through an observed transition.
            current = self.read()
            while not reached(current, self.state):
                self.deadline.pause()
                current = self.read()
            return self.result(completed=True, observation='final')
        except ManifoldError as exc:
            result = self.result(observation='pre_action' if self.mutation_attempted and not self.submitted else 'current')
            result.update(last_state=self.vm.get('state') if self.vm else None,
                          last_lcm_state=self.vm.get('lcm_state') if self.vm else None)
            if exc.status is not None:
                result['status'] = exc.status
            message = '{} (vm_id={}, last_state={}, last_lcm_state={}, submitted={}, outcome_unknown={})'.format(
                exc, self.vm_id, result['last_state'], result['last_lcm_state'], self.submitted, self.outcome_unknown,
            )
            raise PowerError(message, result) from exc
