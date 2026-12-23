#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Discover HyperCloud clusters."""

DOCUMENTATION = r'''
module: cluster_info
short_description: Discover HyperCloud clusters
description:
  - Lists clusters or reads one by ID through the Manifold v2 API.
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
- name: List clusters using environment credentials
  hypercloud.ansible.cluster_info:
  register: discovery
'''

RETURN = r'''
clusters:
  description: Matching raw API objects. Unmatched filters return an empty list.
  returned: success
  type: list
  elements: dict
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_info import main as resource_info_main


def main():
    resource_info_main('cluster')


if __name__ == '__main__':
    main()
