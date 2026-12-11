#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Legacy entry point; install hypercloud.ansible and use its fully qualified name."""

from ansible_collections.hypercloud.ansible.plugins.module_utils.vm import main


if __name__ == '__main__':
    main()
