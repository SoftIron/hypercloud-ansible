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
  - Inherits disks and NICs from the selected template unless O(nics) or O(disks) override them at creation.
  - Attachment to existing VMs and migration are separate operations; see M(hypercloud.ansible.vm_nic) and M(hypercloud.ansible.vm_disk).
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
  nics:
    description:
      - NICs for a new VM. When supplied, the list replaces every NIC defined by the template.
      - On creation the list is sent with instantiation. On later runs the NIC count and observable fields must match and changes
        are rejected, unless O(reconcile_children=true).
    type: list
    elements: dict
    suboptions:
      network_id:
        description: Virtual network ID to attach.
        type: int
        required: true
      security_groups:
        description: Security group IDs applied to this NIC, in order.
        type: list
        elements: int
      ip:
        description: Requested IP address. Combine with O(nics[].method=static) to configure it statically in the guest.
        type: str
      method:
        description:
          - Guest address configuration method, sent as C(METHOD) on the NIC, for example C(static) or C(dhcp).
          - Passed through unvalidated; the accepted values and whether the platform honors it depend on the deployment.
        type: str
      mac:
        description: Requested MAC address.
        type: str
      model:
        description: NIC model, such as C(virtio).
        type: str
  disks:
    description:
      - Disks for a new VM. When supplied, the list replaces every disk defined by the template, so list all disks wanted.
      - On creation the list is sent with instantiation. On later runs the disk count and observable fields must match and changes
        are rejected, unless O(reconcile_children=true).
    type: list
    elements: dict
    suboptions:
      image_id:
        description: Image ID to clone or attach. Omit for a volatile disk, which requires O(disks[].size).
        type: int
      size:
        description: Disk size in MiB. For an image-backed disk it overrides the image size.
        type: int
      target:
        description: Device target such as C(vda).
        type: str
      persistent:
        description: Whether the image is attached persistently.
        type: bool
  vm_group:
    description:
      - Place a new VM in an existing VM group (placement and affinity rules); create groups with M(hypercloud.ansible.vm_group).
      - Creation-only. Sent as a C(VMGROUP) vector; a later run fails if the VM is observably in a different group.
    type: dict
    suboptions:
      group_id:
        description: VM group ID.
        type: int
        required: true
      role:
        description: Role name defined in the group. Required by the platform when the group defines roles.
        type: str
  reconcile_children:
    description:
      - Apply O(nics) and O(disks) to an existing VM instead of rejecting differences.
      - Additive only. Missing NICs and disks are attached, missing NIC security groups are added, and smaller disks are grown.
      - NICs are matched by network ID (and MAC if given). Disks are matched by target, or by image ID when no target is given, so each disk needs one of them.
      - Nothing is ever detached, shrunk, or have its security groups removed. Attributes that cannot change in place,
        such as a NIC IP or a disk image, fail instead of being replaced.
      - Ignored when creating, where the lists are sent with instantiation.
    type: bool
    default: false
    version_added: "0.5.2"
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
    description:
      - Use C(terminate-hard) instead of graceful C(terminate). Valid only with O(state=absent).
      - Since 0.6.0, also required to delete a VM whose last operation failed, such as one that did not boot. This uses the
        administrative C(delete) recovery operation.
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

- name: Create a VM with explicit networking, security groups, and disk sizes
  hypercloud.ansible.vm:
    name: web01
    template_id: 42
    nics:
      - network_id: 5
        security_groups: [0, 12]
        ip: 192.168.6.27
        method: static
    disks:
      - image_id: 17
        size: 51200
        target: vda
      - size: 102400
        target: vdb

- name: Create a VM in an anti-affinity group
  hypercloud.ansible.vm:
    name: web02
    template_id: 42
    vm_group:
      group_id: 9
      role: web

- name: Add a NIC, a security group, and grow a disk on an existing VM
  hypercloud.ansible.vm:
    name: web01
    reconcile_children: true
    nics:
      - network_id: 5
        security_groups: [0, 12]
    disks:
      - target: vda
        size: 102400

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
from ansible_collections.hypercloud.ansible.plugins.module_utils.masking import release_common_values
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
            nics=dict(type='list', elements='dict', options=dict(
                network_id=dict(type='int', required=True), security_groups=dict(type='list', elements='int'),
                ip=dict(type='str'), method=dict(type='str'), mac=dict(type='str'), model=dict(type='str'))),
            disks=dict(type='list', elements='dict', options=dict(
                image_id=dict(type='int'), size=dict(type='int'), target=dict(type='str'), persistent=dict(type='bool'))),
            vm_group=dict(type='dict', options=dict(group_id=dict(type='int', required=True), role=dict(type='str'))),
            reconcile_children=dict(type='bool', default=False),
            hold=dict(type='bool', default=False), disk_copy=dict(type='bool', default=False),
            allow_shutdown=dict(type='bool', default=False), enforce_capacity=dict(type='bool', default=True),
            disk_policy=dict(type='str', default='preserve_persistent', choices=['preserve_persistent', 'discard_nonpersistent']),
            force=dict(type='bool', default=False), wait=dict(type='bool', default=True),
            wait_timeout=dict(type='float', default=300), poll_interval=dict(type='float', default=2),
        ),
        required_one_of=[['username', 'token'], ['vm_id', 'name']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token']], supports_check_mode=True,
    )
    params = release_common_values(module)
    try:
        client = ManifoldClient(**{key: params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        result = VMOperation(client, params, check_mode=module.check_mode, diff=bool(module._diff)).run()
    except ProvisionError as exc:
        module.fail_json(msg=str(exc), **exc.result)
    except ManifoldError as exc:
        module.fail_json(msg=str(exc), changed=False, submitted=False, outcome_unknown=False, completed=False)
    module.exit_json(**result)


if __name__ == '__main__':
    main()
