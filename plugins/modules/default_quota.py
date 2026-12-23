#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud default_quota module."""

DOCUMENTATION = r'''
module: default_quota
short_description: Manage HyperCloud default quotas
description:
- Sets the limits that apply to users or groups without their own quota.
- Supplied limits are merged with existing nonzero limits. The API does not distinguish an unset limit from zero.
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
    description: Whether to manage the default quota of users or of groups.
    required: true
    choices:
    - user
    - group
  instance_quota:
    type: dict
    description: Supplied CPU, memory, instances, running limits, or system_disk_size; usage counters are rejected.
  datastore_quota:
    type: list
    description: Unique dictionaries with id and size/images limits.
    elements: dict
  network_quota:
    type: list
    description: Unique dictionaries with id and leases limit.
    elements: dict
  image_quota:
    type: list
    description: Unique dictionaries with id and running_instances limit.
    elements: dict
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
- name: Limit every user to ten VMs by default
  hypercloud.ansible.default_quota:
    resource_type: user
    instance_quota:
      instances: 10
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
    run_module('default_quota')


if __name__ == '__main__':
    main()
