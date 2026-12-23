#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud user_group module."""

DOCUMENTATION = r'''
module: user_group
short_description: Manage HyperCloud user group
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
  user_id:
    type: int
    description: User ID whose secondary membership is managed.
    required: true
  group_id:
    type: int
    description: Group ID to add/remove.
    required: true
  state:
    type: str
    description: Ensure secondary membership; primary group removal is refused.
    default: present
    choices:
    - present
    - absent
  primary:
    type: bool
    description: Make the group the primary group of the user. The platform decides whether the user stays in the previous primary group.
    default: false
    version_added: 0.6.0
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
- name: Manage user group
  hypercloud.ansible.user_group:
    user_id: 1
    group_id: 1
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
    run_module('user_group')


if __name__ == '__main__':
    main()
