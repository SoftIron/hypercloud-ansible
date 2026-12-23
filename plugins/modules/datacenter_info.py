#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Discover HyperCloud datacenters."""

DOCUMENTATION = r'''
module: datacenter_info
short_description: Discover HyperCloud datacenters
description:
  - Lists datacenters or reads one by ID through the Manifold v2 API.
  - The name filter is exact and case-sensitive.
version_added: "0.6.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
options:
  resource_id:
    description: Nonnegative resource ID, including zero. Mutually exclusive with O(name).
    type: int
  name:
    description: Exact case-sensitive name filter.
    type: str
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read without submitting changes.
    support: full
  diff_mode:
    description: Configuration diffs are not returned.
    support: none
'''

EXAMPLES = r'''
- name: List datacenters using environment credentials
  hypercloud.ansible.datacenter_info:
  register: discovery
'''

RETURN = r'''
datacenters:
  description: Matching raw API objects. Unmatched filters return an empty list.
  returned: success
  type: list
  elements: dict
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_info import main as resource_info_main


def main():
    resource_info_main('datacenter')


if __name__ == '__main__':
    main()
