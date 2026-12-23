#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Read the HyperCloud core version."""

DOCUMENTATION = r'''
module: system_info
short_description: Read the HyperCloud core version
description:
  - Reads the core system version through the Manifold v2 API.
  - The system configuration is not returned because it contains credentials.
version_added: "0.6.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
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
- name: Read the version using environment credentials
  hypercloud.ansible.system_info:
  register: system
'''

RETURN = r'''
version:
  description: Core system version.
  returned: success
  type: str
'''

from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_info import system_main


def main():
    system_main()


if __name__ == '__main__':
    main()
