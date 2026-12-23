#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Focused HyperCloud network_lease module."""

DOCUMENTATION = r'''
module: network_lease
short_description: Hold or release HyperCloud network addresses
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
  ip:
    type: str
    description: Address to hold or release; mutually exclusive with mac.
  mac:
    type: str
    description: MAC address to hold or release; mutually exclusive with ip.
  state:
    type: str
    description: Hold the address so it is not assigned automatically, or release a held address. Addresses in use are refused.
    default: held
    choices:
    - held
    - released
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
- name: Keep an address out of automatic assignment
  hypercloud.ansible.network_lease:
    network_id: 5
    ip: 192.0.2.10

- name: Release the address
  hypercloud.ansible.network_lease:
    network_id: 5
    ip: 192.0.2.10
    state: released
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
    run_module('network_lease')


if __name__ == '__main__':
    main()
