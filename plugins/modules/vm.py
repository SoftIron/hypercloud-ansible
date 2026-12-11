#!/usr/bin/python
# Copyright: HyperCloud Ansible contributors
# GNU General Public License version 3 or later (see LICENSE).
"""Create, reconcile, and terminate template-based VMs."""

DOCUMENTATION = r'''
module: vm
short_description: Provision and reconcile HyperCloud VMs
description:
  - Creates VMs through the Manifold v2 template-instantiation API.
  - Manages only supplied name, sizing, metadata, and future scheduling requirements.
  - Inherits disks and NICs from the selected template; attachment and migration are separate operations.
  - Existing VM context changes and automatic recreation are rejected.
version_added: "0.3.0"
extends_documentation_fragment:
  - hypercloud.ansible.connection
options:
  vm_id:
    description: Explicit nonnegative VM ID. A missing ID is never replaced by creating another VM.
    type: int
  name:
    description:
      - Exact case-sensitive lookup name when O(vm_id) is omitted. Required to create.
      - Desired name for rename when O(vm_id) is supplied. Ambiguous name lookup fails.
    type: str
  state:
    description: Ensure a VM is present, or terminate it and wait for absence or the terminal C(done) state.
    type: str
    default: present
    choices: [present, absent]
  template_id:
    description:
      - Nonnegative source template ID, required only when creating.
      - When supplied for an existing VM, its recorded template origin must match. No recreation occurs.
    type: int
  user_id:
    description: Owner scope for selecting existing VMs. Missing scoped names cannot create; creation uses the authenticated owner.
    type: int
  group_id:
    description: Group scope for selecting existing VMs. Missing scoped names cannot create.
    type: int
  cpu:
    description: Positive CPU allocation, which may be fractional.
    type: float
  vcpu:
    description: Positive virtual CPU count.
    type: int
  memory:
    description: Positive memory size in MiB.
    type: int
  metadata:
    description:
      - Scalar user-template attributes to merge. Keys are normalized to uppercase.
      - Unspecified keys are preserved. An empty dictionary manages no keys and does not delete attributes.
      - Structural, sizing, and scheduling keys are reserved. Values are redacted from module output and diffs.
    type: dict
  scheduling_requirements:
    description: Scheduler expression stored as C(SCHED_REQUIREMENTS). Affects future placement; does not migrate a VM.
    type: str
  datastore_requirements:
    description: Scheduler expression stored as C(SCHED_DS_REQUIREMENTS). Affects future placement; does not move storage.
    type: str
  context:
    description:
      - Scalar contextualization attributes for creation. Supply the complete desired context vector when overriding a template.
      - Supplied keys must match on subsequent runs; changing them on an existing VM is rejected.
      - Values are hidden. Guest interpretation and cloud-init integration depend on the selected template.
    type: dict
  ssh_public_key:
    description: Creation-time C(SSH_PUBLIC_KEY) context value. Must match if supplied again for an existing VM.
    type: str
  user_data:
    description:
      - Creation-time startup script, encoded into C(START_SCRIPT_BASE64) context.
      - This is the HyperShell startup-script convention, not an automatic cloud-init user-data format.
      - Must match on subsequent runs. Its plaintext and encoded value are hidden.
    type: str
  hold:
    description: Hold a newly instantiated VM. Used only for creation; does not enforce existing power state.
    type: bool
    default: false
  disk_copy:
    description: Pass the API disk-copy flag during creation only. Does not manage existing backing images.
    type: bool
    default: false
  allow_shutdown:
    description:
      - Permit a running VM to be powered off for resizing and resumed after successful reconciliation.
      - Requires O(wait=true). Resizing otherwise requires an off or undeployed VM.
      - A failed update can leave the VM off; inspect the returned mutation context before retrying.
    type: bool
    default: false
  enforce_capacity:
    description: Pass capacity enforcement to the resize API.
    type: bool
    default: true
  disk_policy:
    description:
      - V(preserve_persistent) rejects termination unless every disk is explicitly marked persistent, or the disk list is empty.
      - V(discard_nonpersistent) permits platform termination cleanup, including disposal of nonpersistent disks.
      - No image-delete or image-backup API is called. Retention of persistent backing images follows platform behavior.
      - This option is used only for O(state=absent).
    type: str
    default: preserve_persistent
    choices: [preserve_persistent, discard_nonpersistent]
  force:
    description: Use C(terminate-hard) instead of graceful C(terminate). Valid only with O(state=absent).
    type: bool
    default: false
  wait:
    description:
      - Wait for stable creation/configuration, or termination completion.
      - Present manages existence and configuration, not running state. Use M(hypercloud.ansible.vm_power) for power intent.
      - With V(false), accepted changes return O(wait=false) submission-only observations and RV(completed=false).
    type: bool
    default: true
  wait_timeout:
    description: Finite positive total operation budget in seconds, including reads, login, mutations, and polling when waiting.
    type: float
    default: 300
  poll_interval:
    description: Finite positive seconds between polls.
    type: float
    default: 2
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
attributes:
  check_mode:
    description: Read and predict changes without mutating resources or polling.
    support: full
  diff_mode:
    description: Show managed configuration and existence changes with metadata and context values redacted.
    support: full
notes:
  - Names are unique only within the selected visible scope; concurrent creators need external serialization.
  - Uncertain mutation outcomes fail without replay. Inspect the VM before retrying a failed creation.
  - The legacy M(hypercloud.ansible.hypercloud_vm) module retains its previous behavior.
'''

EXAMPLES = r'''
- name: Ensure an application VM exists
  hypercloud.ansible.vm:
    name: app01
    template_id: 42
    vcpu: 2
    memory: 2048
  register: app

- name: Resize an existing VM with an explicit shutdown allowance
  hypercloud.ansible.vm:
    vm_id: "{{ app.vm_id }}"
    memory: 4096
    allow_shutdown: true

- name: Remove the application VM and permit disposal of its nonpersistent disks
  hypercloud.ansible.vm:
    vm_id: "{{ app.vm_id }}"
    state: absent
    disk_policy: discard_nonpersistent
'''

RETURN = r'''
vm_id:
  description: Selected or newly returned VM ID. Null for a predicted creation or unmatched name.
  returned: when reconciliation starts
  type: int
vm:
  description: Last observed summary with identity, state, and sizing fields; excludes raw templates, metadata, and context.
  returned: when reconciliation starts
  type: dict
actions:
  description: Accepted mutation names, or predicted actions in check mode.
  returned: when reconciliation starts
  type: list
  elements: str
submitted:
  description: Whether any mutation received a successful HTTP response.
  returned: when reconciliation starts
  type: bool
mutation_attempted:
  description: Whether a mutation request path was entered.
  returned: when reconciliation starts
  type: bool
outcome_unknown:
  description: Whether a failed mutation may have been accepted. Such failures report changed.
  returned: when reconciliation starts
  type: bool
completed:
  description: Whether the requested existence and managed configuration were observed.
  returned: when reconciliation starts
  type: bool
last_state:
  description: Last raw VM state when reconciliation fails.
  returned: on reconciliation failure
  type: raw
last_lcm_state:
  description: Last raw lifecycle state when reconciliation fails.
  returned: on reconciliation failure
  type: raw
pending_action:
  description: Mutation whose request failed, if applicable.
  returned: on reconciliation failure
  type: str
'''

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.provision import ProvisionError, VMOperation


def main():
    module = AnsibleModule(
        argument_spec=dict(
            **connection_argument_spec(), vm_id=dict(type='int'), name=dict(type='str'), template_id=dict(type='int'),
            state=dict(type='str', default='present', choices=['present', 'absent']),
            user_id=dict(type='int'), group_id=dict(type='int'), cpu=dict(type='float'), vcpu=dict(type='int'), memory=dict(type='int'),
            metadata=dict(type='dict', no_log=True), context=dict(type='dict', no_log=True),
            scheduling_requirements=dict(type='str'), datastore_requirements=dict(type='str'),
            ssh_public_key=dict(type='str', no_log=True), user_data=dict(type='str', no_log=True),
            hold=dict(type='bool', default=False), disk_copy=dict(type='bool', default=False),
            allow_shutdown=dict(type='bool', default=False), enforce_capacity=dict(type='bool', default=True),
            disk_policy=dict(type='str', default='preserve_persistent', choices=['preserve_persistent', 'discard_nonpersistent']),
            force=dict(type='bool', default=False), wait=dict(type='bool', default=True),
            wait_timeout=dict(type='float', default=300), poll_interval=dict(type='float', default=2),
        ),
        required_one_of=[['username', 'token'], ['vm_id', 'name']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token']], supports_check_mode=True,
    )
    try:
        client = ManifoldClient(**{key: module.params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        result = VMOperation(client, module.params, check_mode=module.check_mode, diff=bool(module._diff)).run()
    except ProvisionError as exc:
        module.fail_json(msg=str(exc), **exc.result)
    except ManifoldError as exc:
        module.fail_json(msg=str(exc), changed=False, submitted=False, outcome_unknown=False, completed=False)
    module.exit_json(**result)


if __name__ == '__main__':
    main()
