#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud router_instantiate module."""

DOCUMENTATION = r'''
module: router_instantiate
short_description: Create the VMs of a HyperCloud virtual router
description:
- Creates the router VMs from a virtual router template, once. Rerunning with the same count is unchanged.
- Waiting confirms that the router lists its instances, not that they are running. Use M(hypercloud.ansible.vm_info) to check them.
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
  router_id:
    type: int
    description: Existing router ID.
    required: true
  template_id:
    type: int
    description: VM template for the router instances. It must be a virtual router template.
    required: true
  count:
    type: int
    description: Number of router VMs; use more than one for high availability. A router that already has a different number of instances is refused.
    default: 1
  name:
    type: str
    description: Name for the router VMs; the platform chooses when omitted.
  hold:
    type: bool
    description: Create the router VMs in the hold state instead of scheduling them.
    default: false
  attributes:
    type: dict
    description: Additional VM template attributes for the instances; values hidden.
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
- name: Start a highly available router
  hypercloud.ansible.router_instantiate:
    router_id: 4
    template_id: 12
    count: 2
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
instances:
  description: VM IDs listed by the router.
  returned: when the operation starts
  type: list
  elements: int
completed:
  description: Observable requested configuration/absence was confirmed; not guest readiness or opaque action completion.
  returned: when the operation starts
  type: bool
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.phase4 import main as run_module


def main():
    run_module('router_instantiate')


if __name__ == '__main__':
    main()
