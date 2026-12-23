#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Manage VM power state with bounded completion polling."""

DOCUMENTATION = r'''
module: vm_power
short_description: Manage HyperCloud VM power and wait for completion
description:
  - Manages a VM selected by explicit ID through the Manifold v2 API.
  - Waits for existing transitions before deciding whether a new action is necessary.
  - Reads named states, including the API value C(off) and legacy alias C(poweroff).
  - Unknown, numeric, failed, and terminal states fail without submitting another action.
version_added: "0.2.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
  - hypercloud.ansible.wait
options:
  vm_id:
    description: Nonnegative VM ID, including zero.
    type: int
    required: true
  state:
    description:
      - V(running) resumes an off, stopped, suspended, or undeployed VM, and releases a held VM for scheduling.
      - V(poweredoff) powers off a running VM while retaining its deployment.
      - V(stopped) sends C(stop), matching the existing stop/undeploy interface.
      - V(suspended) suspends a running VM on its host. Available since 0.6.0.
      - V(undeployed) shuts down a running VM and removes it from its host. Available since 0.6.0.
      - V(rebooted) reboots a running VM and reports changed on each invocation; requires O(wait=false).
    type: str
    required: true
    choices: [running, poweredoff, stopped, suspended, undeployed, rebooted]
  force:
    description: Use the hard action for V(poweredoff), V(undeployed), or V(rebooted). Invalid for other states.
    type: bool
    default: false
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read and predict without submitting resource changes.
    support: full
  diff_mode:
    description: Configuration diffs are not returned.
    support: none
notes:
  - No transport failure or server error causes a power action to be replayed.
  - Check mode on a transitional VM fails rather than predicting an unsafe action.
  - Waiting establishes hypervisor state, not guest readiness or application health.
'''

EXAMPLES = r'''
- name: Start a VM and wait for running state
  hypercloud.ansible.vm_power:
    vm_id: 7
    state: running
    wait_timeout: 300

- name: Request a graceful reboot without claiming completion
  hypercloud.ansible.vm_power:
    vm_id: 7
    state: rebooted
    wait: false
'''

RETURN = r'''
vm_id:
  description: Requested VM ID.
  returned: always
  type: int
vm:
  description: Last observed VM object, or null if the first read failed.
  returned: always
  type: dict
action:
  description: Submitted or predicted API action, or null if no action was needed.
  returned: always
  type: str
response:
  description: Unmodified action response, or null if no response was received.
  returned: always
  type: raw
submitted:
  description: Whether an action received a successful HTTP response in this invocation.
  returned: always
  type: bool
mutation_attempted:
  description: Whether this invocation entered the action request path.
  returned: always
  type: bool
outcome_unknown:
  description: Whether a failed action request may have been accepted. Such failures report changed.
  returned: always
  type: bool
completed:
  description: Whether the desired stable state was observed. False for predictions and submission-only changes.
  returned: always
  type: bool
vm_observation:
  description: C(pre_action), C(final), or C(current), describing the returned VM observation.
  returned: always
  type: str
last_state:
  description: Last observed raw VM state when a power operation fails.
  returned: on operation failure
  type: raw
last_lcm_state:
  description: Last observed raw lifecycle state when a power operation fails.
  returned: on operation failure
  type: raw
'''

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.power import PowerError, PowerOperation


def main():
    module = AnsibleModule(
        argument_spec=dict(
            **connection_argument_spec(), vm_id=dict(type='int', required=True),
            state=dict(type='str', required=True, choices=['running', 'poweredoff', 'stopped', 'suspended', 'undeployed', 'rebooted']),
            force=dict(type='bool', default=False), wait=dict(type='bool', default=True),
            wait_timeout=dict(type='float', default=300), poll_interval=dict(type='float', default=2),
        ),
        required_one_of=[['username', 'token']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token']], supports_check_mode=True,
    )
    try:
        client = ManifoldClient(**{key: module.params[key] for key in connection_argument_spec()},
                                register_secret=module.no_log_values.add)
        operation = PowerOperation(client, check_mode=module.check_mode, **{
            key: module.params[key] for key in ('vm_id', 'state', 'force', 'wait', 'wait_timeout', 'poll_interval')
        })
        result = operation.run()
    except PowerError as exc:
        module.fail_json(msg=str(exc), **exc.result)
    except ManifoldError as exc:
        module.fail_json(msg=str(exc), changed=False, vm_id=module.params['vm_id'], submitted=False,
                         mutation_attempted=False, outcome_unknown=False, completed=False)
    module.exit_json(**result)


if __name__ == '__main__':
    main()
