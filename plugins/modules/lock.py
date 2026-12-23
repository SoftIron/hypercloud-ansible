#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud lock module."""

DOCUMENTATION = r'''
module: lock
short_description: Lock or unlock HyperCloud resources
description:
- Uses verified Manifold v2 endpoints with scoped identity and bounded observation.
- Only supplied fields are managed. Uncertain mutations fail without replay.
- See docs/Management.md for API contracts, resource-specific limits, and live test instructions.
version_added: 0.6.0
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
  resource_type:
    type: str
    description: Resource to lock or unlock.
    required: true
    choices:
    - vm
    - template
    - image
    - network
    - router
    - vm_group
    - marketplace_app
  resource_id:
    type: int
    description: Existing resource ID.
    required: true
  state:
    type: str
    description: Desired lock state.
    default: locked
    choices:
    - locked
    - unlocked
  level:
    type: str
    description: Lock level, required when locking. Existing lock levels are not observable; unlock first to change one.
    choices:
    - use
    - manage
    - admin
    - all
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
- name: Protect a VM from changes
  hypercloud.ansible.lock:
    resource_type: vm
    resource_id: 7
    level: manage

- name: Unlock the VM
  hypercloud.ansible.lock:
    resource_type: vm
    resource_id: 7
    state: unlocked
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
    run_module('lock')


if __name__ == '__main__':
    main()
