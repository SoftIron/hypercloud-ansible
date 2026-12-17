#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud vm_group module."""

DOCUMENTATION = r'''
module: vm_group
short_description: Manage HyperCloud VM groups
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
  resource_id:
    type: int
    description: Nonnegative explicit resource ID. Missing IDs are never silently replaced.
  name:
    type: str
    description: Exact scoped lookup name or desired rename when resource_id is supplied.
  user_id:
    type: int
    description: Existing-resource owner scope; creation uses the authenticated owner.
  group_id:
    type: int
    description: Existing-resource group scope; creation uses the authenticated owner.
  state:
    type: str
    description: Ensure resource existence or delete it. Deletion does not remove dependent resources explicitly.
    default: present
    choices:
    - present
    - absent
  attributes:
    type: dict
    description: Managed scalar/vector template attributes; uppercase keys, merge updates, omitted keys preserved, values hidden.
  roles:
    type: list
    elements: dict
    description:
      - Roles to manage. Sent as ROLE vectors in the order given; VMs reference a role by name.
      - Matching is by position, so keep the order stable between runs.
    suboptions:
      name:
        type: str
        required: true
        description: Role name.
      policy:
        type: str
        description: Placement policy among the VMs of this role.
        choices: [none, affined, anti_affined]
      host_affined:
        type: list
        elements: int
        description: Host IDs the role must run on.
      host_anti_affined:
        type: list
        elements: int
        description: Host IDs the role must avoid.
  affined:
    type: list
    elements: str
    description: Role names that must be placed on the same host.
  anti_affined:
    type: list
    elements: str
    description: Role names that must be placed on different hosts.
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
- name: Create a VM group that spreads web VMs across hosts
  hypercloud.ansible.vm_group:
    name: web-stack
    roles:
      - name: web
        policy: anti_affined
      - name: db
    state: present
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
    run_module('vm_group')


if __name__ == '__main__':
    main()
