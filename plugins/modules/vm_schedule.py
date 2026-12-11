#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud vm_schedule module."""

DOCUMENTATION = r'''
module: vm_schedule
short_description: Manage HyperCloud vm schedule
description:
- Uses verified Manifold v2 endpoints with scoped identity and bounded observation.
- Only supplied fields are managed. Uncertain mutations fail without replay.
- See docs/Management.md for API contracts, resource-specific limits, and live test instructions.
version_added: 0.4.0
extends_documentation_fragment:
- hypercloud.ansible.connection
options:
  wait:
    type: bool
    description: Wait for observable configuration or absence; not guest/application readiness.
    default: true
  wait_timeout:
    type: float
    description: Finite positive total wait budget in seconds, shared across reads, login, and mutations.
    default: 300
  poll_interval:
    type: float
    description: Finite positive seconds between observations.
    default: 2
  vm_id:
    type: int
    description: Existing VM ID.
    required: true
  item_id:
    type: int
    description: Explicit existing disk/NIC/snapshot/schedule ID.
  state:
    type: str
    description: Desired child state. Restore is an always-changing action requiring wait=false.
    default: present
    choices:
    - present
    - absent
  action:
    type: str
    description: Scheduled power/snapshot action.
    choices:
    - poweroff
    - poweroff-hard
    - resume
    - stop
    - suspend
    - terminate
    - terminate-hard
    - reboot
    - reboot-hard
    - snapshot
    - snapshot-revert
    - snapshot-delete
    - undeploy
    - undeploy-hard
  time:
    type: int
    description: Positive absolute Unix timestamp; relative times are not idempotent and are unsupported.
  repeat:
    type: int
    description: Nonnegative API repeat value, if managed.
  args:
    type: str
    description: Optional schedule action arguments.
  attributes:
    type: dict
    description: Additional schedule fields, such as DAYS and END_TYPE.
author:
- HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read and predict without submitting changes or polling.
    support: full
  diff_mode:
    description: Configuration diffs are not returned; sensitive inputs are hidden.
    support: none
'''

EXAMPLES = r'''
- name: Manage vm schedule
  hypercloud.ansible.vm_schedule:
    vm_id: 1
    item_id: 1
'''

RETURN = r'''
resource_id:
  description: Selected or newly observed resource/child ID; null for predicted allocations.
  returned: when the operation starts
  type: int
actions:
  description: Accepted or predicted actions in execution order.
  returned: when the operation starts
  type: list
  elements: str
submitted:
  description: At least one mutation received HTTP success.
  returned: when the operation starts
  type: bool
mutation_attempted:
  description: The mutation request path was entered.
  returned: when the operation starts
  type: bool
outcome_unknown:
  description: A failed mutation may have been accepted.
  returned: when the operation starts
  type: bool
completed:
  description: Observable requested configuration/absence was confirmed; not guest readiness or opaque action completion.
  returned: when the operation starts
  type: bool
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.phase4 import main as run_module


def main():
    run_module('vm_schedule')


if __name__ == '__main__':
    main()
