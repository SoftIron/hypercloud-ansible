#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud network_address_range module."""

DOCUMENTATION = r'''
module: network_address_range
short_description: Manage HyperCloud network address ranges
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
  network_id:
    type: int
    description: Existing network ID.
    required: true
  ar_id:
    type: int
    description: Existing address range ID. Otherwise the range is selected by its first ip, or by mac when ip is omitted.
  state:
    type: str
    description: Ensure the range exists or remove it. Ranges reserved from a parent network are freed.
    default: present
    choices:
    - present
    - absent
  type:
    type: str
    description: Address range type, required for creation.
    choices:
    - ip4
    - ip6
    - ip4_6
    - ether
  ip:
    type: str
    description: First IPv4 address of the range.
  mac:
    type: str
    description: First MAC address of the range.
  size:
    type: int
    description: Number of addresses, required for creation; the only property that can be updated.
  global_prefix:
    type: str
    description: Creation-only IPv6 global prefix.
  ula_prefix:
    type: str
    description: Creation-only IPv6 unique local prefix.
  force:
    type: bool
    description: Request forced deletion of the range.
    default: false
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
- name: Add fifty IPv4 addresses
  hypercloud.ansible.network_address_range:
    network_id: 5
    type: ip4
    ip: 192.0.2.100
    size: 50

- name: Remove the range
  hypercloud.ansible.network_address_range:
    network_id: 5
    ip: 192.0.2.100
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
    run_module('network_address_range')


if __name__ == '__main__':
    main()
