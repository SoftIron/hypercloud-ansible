#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Read VM data without power operations."""

DOCUMENTATION = r'''
module: vm_info
short_description: Discover HyperCloud virtual machines
description:
  - Lists VMs or reads one VM by ID through the Manifold v2 API.
  - Name filtering is exact and case-sensitive and can return multiple matches.
version_added: "0.2.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
options:
  vm_id:
    description: VM ID, including zero. Mutually exclusive with O(name).
    type: int
  name:
    description: Exact name filter. Mutually exclusive with O(vm_id).
    type: str
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read and predict without submitting resource changes.
    support: full
  diff_mode:
    description: Configuration diffs are not returned.
    support: none
'''

EXAMPLES = r'''
- name: List VMs using environment credentials
  hypercloud.ansible.vm_info:
  register: discovery

- name: Read a VM
  hypercloud.ansible.vm_info:
    vm_id: 7
'''

RETURN = r'''
vms:
  description: Matching unmodified API objects. An unmatched name returns an empty list.
  returned: success
  type: list
  elements: dict
'''

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


def main():
    module = AnsibleModule(
        argument_spec=dict(**connection_argument_spec(), vm_id=dict(type='int'), name=dict(type='str')),
        required_one_of=[['username', 'token']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token'], ['vm_id', 'name']],
        supports_check_mode=True,
    )
    if module.params['vm_id'] is not None and module.params['vm_id'] < 0:
        module.fail_json(msg='vm_id must be nonnegative')
    try:
        client = ManifoldClient(**{key: module.params[key] for key in connection_argument_spec()},
                                register_secret=module.no_log_values.add)
        vms = client.vms(module.params['vm_id'])
        if module.params['name'] is not None:
            vms = [vm for vm in vms if vm.get('name') == module.params['name']]
    except ManifoldError as exc:
        result = dict(msg=str(exc), changed=False)
        if exc.status is not None:
            result['status'] = exc.status
        module.fail_json(**result)
    module.exit_json(changed=False, vms=vms)


if __name__ == '__main__':
    main()
