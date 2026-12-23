#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud router_nic module."""

DOCUMENTATION = r'''
module: router_nic
short_description: Manage the network interfaces of a HyperCloud virtual router
description:
- Adds or removes router NICs. NICs are observed through the router template text.
- Changing an existing NIC is refused; remove it and add it again.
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
  nic_id:
    type: int
    description: Existing router NIC ID. Otherwise the NIC is selected by network_id, and by ip when supplied.
  network_id:
    type: int
    description: Network of the NIC, required for creation.
  ip:
    type: str
    description: IPv4 address to request for the NIC.
  floating_ip:
    type: bool
    description: Whether the address floats between the router instances.
  attributes:
    type: dict
    description: Additional scalar NIC fields; no implicit replacement.
  state:
    type: str
    description: Add or remove the NIC. This also changes the running router instances.
    default: present
    choices:
    - present
    - absent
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
- name: Connect the router to a network with a floating address
  hypercloud.ansible.router_nic:
    router_id: 4
    network_id: 7
    ip: 192.0.2.1
    floating_ip: true

- name: Disconnect the router from a network
  hypercloud.ansible.router_nic:
    router_id: 4
    network_id: 7
    state: absent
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
    run_module('router_nic')


if __name__ == '__main__':
    main()
