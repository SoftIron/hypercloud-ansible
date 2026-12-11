#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Discover HyperCloud marketplace_apps."""

DOCUMENTATION = r'''
module: marketplace_app_info
short_description: Discover HyperCloud marketplace_apps
description:
  - Lists marketplace_apps or reads one by ID through the Manifold v2 API.
  - Name and ownership filters are exact and may return multiple matches.
version_added: "0.4.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
options:
  resource_id:
    description: Nonnegative resource ID, including zero. Mutually exclusive with O(name).
    type: int
  name:
    description: Exact case-sensitive name filter.
    type: str
  user_id:
    description: Nonnegative owner ID filter, using C(user_id) or C(uid) as exposed by the resource.
    type: int
  group_id:
    description: Nonnegative group ID filter, using C(group_id) or C(gid) as exposed by the resource.
    type: int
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
- name: List marketplace_apps using environment credentials
  hypercloud.ansible.marketplace_app_info:
  register: discovery
'''

RETURN = r'''
marketplace_apps:
  description: Matching raw API objects. Unmatched filters return an empty list.
  returned: success
  type: list
  elements: dict
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_info import main as resource_info_main


def main():
    resource_info_main('marketplace_app')


if __name__ == '__main__':
    main()
