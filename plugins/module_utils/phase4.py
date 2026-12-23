# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Public argument contracts for the focused Phase 4 modules."""
from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.masking import release_common_values
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import OperationError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_crud import ResourceOperation, SPECS
from ansible_collections.hypercloud.ansible.plugins.module_utils.vm_children import ChildOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.administration import AdminOperation, ACLOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.day2 import OPERATIONS
from ansible_collections.hypercloud.ansible.plugins.module_utils.image_upload import ImageUploadOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.routers import RouterInstantiateOperation, RouterNicOperation


OPERATIONS = dict(OPERATIONS, router_instantiate=RouterInstantiateOperation, router_nic=RouterNicOperation)


def option(kind, description, **kwargs):
    return dict(type=kind, description=description, **kwargs)


COMMON = dict(
    wait=option('bool', 'Wait for observable configuration or absence; not guest/application readiness.', default=True),
    wait_timeout=option('float', 'Finite positive total wait budget in seconds, shared across reads, login, and mutations.', default=300),
    poll_interval=option('float', 'Finite positive seconds between observations.', default=2),
)
IDENTITY = dict(
    resource_id=option('int', 'Nonnegative explicit resource ID. Missing IDs are never silently replaced.'),
    name=option('str', 'Exact scoped lookup name or desired rename when resource_id is supplied.'),
    user_id=option('int', 'Existing-resource owner scope; creation uses the authenticated owner.'),
    group_id=option('int', 'Existing-resource group scope; creation uses the authenticated owner.'),
    state=option('str', 'Ensure resource existence or delete it. Deletion does not remove dependent resources explicitly.',
                 default='present', choices=['present', 'absent']),
    attributes=option('dict', 'Managed scalar/vector template attributes; uppercase keys, merge updates, omitted keys preserved, values hidden.', no_log=True),
)
ROLE = dict(
    name=option('str', 'Role name.', required=True),
    policy=option('str', 'Placement policy among the role\'s VMs.', choices=['none', 'affined', 'anti_affined']),
    host_affined=option('list', 'Host IDs the role must run on.', elements='int'),
    host_anti_affined=option('list', 'Host IDs the role must avoid.', elements='int'),
)
EXTRAS = {
    'template': dict(source_id=option('int', 'Source template to clone only when creating.'),
                     disk_copy=option('bool', 'Clone backing disks when cloning a template.', default=False)),
    'image': dict(source_id=option('int', 'Source image to clone only when creating.'),
                  datastore_id=option('int', 'Required import datastore, or optional clone destination datastore.'),
                  enforce_capacity=option('bool', 'Enforce capacity during image import.', default=True),
                  persistent=option('bool', 'Reconcile the image persistence flag through its dedicated endpoint.'),
                  image_type=option('str', 'Image type; changed through its dedicated endpoint on an existing image.', choices=['OS', 'CDROM', 'DATABLOCK']),
                  enabled=option('bool', 'Whether new VMs may use the image. Disabling an image that is in use is refused.')),
    'network': dict(cluster_id=option('int', 'Creation-only network cluster ID.')),
    'security_group': dict(source_id=option('int', 'Source security group to clone only when creating.'),
                           commit=option('bool', 'Commit updates to associated instances and observe propagation queues.', default=False)),
    'vm_group': dict(roles=option('list', 'Roles to manage; ROLE vectors are sent in the order given.', elements='dict', options=ROLE),
                     affined=option('list', 'Role names that must be placed together.', elements='str'),
                     anti_affined=option('list', 'Role names that must be placed apart.', elements='str')),
    'marketplace_app': dict(market_id=option('int', 'Parent marketplace ID for creation; existing parent is read and validated.')),
    'user': dict(target_password=option('str', 'New user password, distinct from the API login password.', no_log=True),
                 auth_driver=option('str', 'Creation-only authentication driver; the platform default applies when omitted.'),
                 group_ids=option('list', 'Group IDs, required when creating a user and ignored afterwards; '
                                  'use user_group for existing memberships.', elements='int'),
                 enabled=option('bool', 'Desired user enabled flag.'),
                 update_password=option('str', 'on_create preserves existing opaque credentials; always explicitly rotates on every invocation.',
                                        default='on_create', choices=['on_create', 'always'], no_log=False)),
}
CHILDREN = {
    'vm_disk': dict(target=option('str', 'Stable disk target for attachment/name-free lookup, such as vdb.'),
                    image_id=option('int', 'Creation-only backing image ID.'), size=option('int', 'Disk size in MiB; growth only.'),
                    persistent=option('bool', 'Creation-time persistence; changes require explicit detach/attach.'),
                    attributes=option('dict', 'Additional scalar disk template fields; no implicit replacement.', no_log=True)),
    'vm_nic': dict(mac=option('str', 'Explicit stable MAC for attachment/lookup; alternatively select existing item_id.'),
                   network_id=option('int', 'Creation-only network ID.'),
                   security_groups=option('list', 'Security group IDs to ensure on the NIC. Additive: groups are attached but never removed.', elements='int'),
                   attributes=option('dict', 'Additional scalar NIC fields; no implicit replacement.', no_log=True)),
    'vm_snapshot': dict(name=option('str', 'Snapshot name, required for creation/name lookup.')),
    'vm_disk_snapshot': dict(name=option('str', 'Snapshot description/name, required for creation/name lookup.'),
                             disk_id=option('int', 'Existing VM disk ID.', required=True)),
    'vm_schedule': dict(action=option('str', 'Scheduled power/snapshot action.', choices=[
        'poweroff', 'poweroff-hard', 'resume', 'stop', 'suspend', 'terminate', 'terminate-hard',
        'reboot', 'reboot-hard', 'snapshot', 'snapshot-revert', 'snapshot-delete', 'undeploy', 'undeploy-hard']),
        time=option('int', 'Positive absolute Unix timestamp; relative times are not idempotent and are unsupported.'),
        repeat=option('int', 'Nonnegative API repeat value, if managed.'),
        args=option('str', 'Optional schedule action arguments.', no_log=True),
        attributes=option('dict', 'Additional schedule fields, such as DAYS and END_TYPE.', no_log=True)),
}
TARGETS = ['vm', 'template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app', 'vm_group']
LOCKABLE = ['vm', 'template', 'image', 'network', 'router', 'vm_group', 'marketplace_app']
ADMIN = {
    'lock': dict(resource_type=option('str', 'Resource to lock or unlock.', required=True, choices=LOCKABLE),
                 resource_id=option('int', 'Existing resource ID.', required=True),
                 state=option('str', 'Desired lock state.', default='locked', choices=['locked', 'unlocked']),
                 level=option('str', 'Lock level, required when locking. Existing lock levels are not observable; unlock first to change one.',
                              choices=['use', 'manage', 'admin', 'all'])),
    'ownership': dict(resource_type=option('str', 'Resource whose ownership is reconciled.', required=True, choices=TARGETS),
                      resource_id=option('int', 'Existing resource ID.', required=True),
                      owner_id=option('int', 'Desired owner ID; omitted owner is preserved.'),
                      group_id=option('int', 'Desired group ID; omitted group is preserved.')),
    'permissions': dict(resource_type=option('str', 'Resource whose permissions are reconciled.', required=True, choices=TARGETS),
                        resource_id=option('int', 'Existing resource ID.', required=True),
                        permissions=option('dict', 'Supplied owner_use/owner_manage/owner_admin and group/other equivalents as booleans.', required=True)),
    'quota': dict(resource_type=option('str', 'Quota subject type.', required=True, choices=['user', 'group']),
                  resource_id=option('int', 'Existing user/group ID.', required=True),
                  instance_quota=option('dict', 'Supplied CPU, memory, instances, running limits, or system_disk_size; usage counters are rejected.'),
                  datastore_quota=option('list', 'Unique dictionaries with id and size/images limits.', elements='dict'),
                  network_quota=option('list', 'Unique dictionaries with id and leases limit.', elements='dict'),
                  image_quota=option('list', 'Unique dictionaries with id and running_instances limit.', elements='dict')),
    'host': dict(host_id=option('int', 'Existing host ID.', required=True),
                 status=option('str', 'Requested host status; does not evacuate or power off the host.', required=True,
                               choices=['enabled', 'disabled', 'offline']),
                 expected_state=option('str', 'Deployment-verified raw state code/string for status; required when the read state is numeric.')),
    'vm_migrate': dict(vm_id=option('int', 'Existing VM ID.', required=True),
                       host_id=option('int', 'Destination host ID.', required=True),
                       live=option('bool', 'Request live migration, otherwise request poweroff migration.', default=True),
                       allow_shutdown=option('bool', 'Explicitly permit disruption during offline migration.', default=False)),
    'user_group': dict(user_id=option('int', 'User ID whose secondary membership is managed.', required=True),
                       group_id=option('int', 'Group ID to add/remove.', required=True),
                       state=option('str', 'Ensure secondary membership; primary group removal is refused.',
                                    default='present', choices=['present', 'absent']),
                       primary=option('bool', 'Make the group the primary group of the user. The platform decides whether the '
                                      'user stays in the previous primary group.', default=False)),
    'group_admin': dict(group_id=option('int', 'Existing group ID.', required=True),
                        user_id=option('int', 'User who administers the group. The platform may require existing membership.', required=True),
                        state=option('str', 'Grant or revoke group administration.', default='present', choices=['present', 'absent'])),
    'acl': dict(user=option('int', 'API-encoded 64-bit principal field; not a plain user ID.', required=True),
                resource=option('int', 'API-encoded 64-bit resource field; not a plain resource ID.', required=True),
                rights=option('int', 'API-encoded rights bitmask.', required=True),
                zone=option('int', 'Optional encoded zone selector; omission matches any zone and ambiguous matches fail.'),
                state=option('str', 'Ensure ACL tuple existence/absence.', default='present', choices=['present', 'absent'])),
}
ADMIN['default_quota'] = dict(ADMIN['quota'], resource_type=option(
    'str', 'Whether to manage the default quota of users or of groups.', required=True, choices=['user', 'group']))
del ADMIN['default_quota']['resource_id']
DAY2 = {
    'vm_deploy': dict(vm_id=option('int', 'Existing pending, held, stopped, or undeployed VM ID.', required=True),
                      host_id=option('int', 'Host to deploy on. A VM already running there is unchanged.', required=True),
                      datastore_id=option('int', 'System datastore ID; the platform chooses when omitted.'),
                      enforce_capacity=option('bool', 'Refuse deployment when the host lacks capacity.', default=True)),
    'vm_recover': dict(vm_id=option('int', 'Existing VM ID.', required=True),
                       operation=option('str', 'Retry the pending driver operation, or declare that it succeeded or failed. '
                                        'Check the VM on its host before declaring an outcome.',
                                        required=True, choices=['retry', 'success', 'failure']),
                       force=option('bool', 'Permit recovery while an operation still appears to be in progress.', default=False)),
    'vm_disk_image': dict(vm_id=option('int', 'Existing VM ID.', required=True),
                          disk_id=option('int', 'Existing VM disk ID.', required=True),
                          name=option('str', 'New image name. An existing visible image with this exact name is left unchanged.', required=True),
                          image_type=option('str', 'Type of the saved image.', default='OS', choices=['OS', 'DATABLOCK']),
                          snapshot_id=option('int', 'Disk snapshot to save; the current disk contents when omitted.')),
    'network_address_range': dict(
        network_id=option('int', 'Existing network ID.', required=True),
        ar_id=option('int', 'Existing address range ID. Otherwise the range is selected by its first ip, or by mac when ip is omitted.'),
        state=option('str', 'Ensure the range exists or remove it. Ranges reserved from a parent network are freed.',
                     default='present', choices=['present', 'absent']),
        type=option('str', 'Address range type, required for creation.', choices=['ip4', 'ip6', 'ip4_6', 'ether']),
        ip=option('str', 'First IPv4 address of the range.'),
        mac=option('str', 'First MAC address of the range.'),
        size=option('int', 'Number of addresses, required for creation; the only property that can be updated.'),
        global_prefix=option('str', 'Creation-only IPv6 global prefix.'),
        ula_prefix=option('str', 'Creation-only IPv6 unique local prefix.'),
        force=option('bool', 'Request forced deletion of the range.', default=False)),
    'network_lease': dict(
        network_id=option('int', 'Existing network ID.', required=True),
        ip=option('str', 'Address to hold or release; mutually exclusive with mac.'),
        mac=option('str', 'MAC address to hold or release; mutually exclusive with ip.'),
        state=option('str', 'Hold the address so it is not assigned automatically, or release a held address. Addresses in use are refused.',
                     default='held', choices=['held', 'released'])),
    'image_snapshot': dict(
        image_id=option('int', 'Existing image ID.', required=True),
        snapshot_id=option('int', 'Existing image snapshot ID.', required=True),
        state=option('str', 'Delete, restore, or flatten the snapshot. Restore and flatten are always-changing actions requiring wait=false.',
                     required=True, choices=['absent', 'restored', 'flattened'])),
    'router_instantiate': dict(
        router_id=option('int', 'Existing router ID.', required=True),
        template_id=option('int', 'VM template for the router instances. It must be a virtual router template.', required=True),
        count=option('int', 'Number of router VMs; use more than one for high availability. '
                     'A router that already has a different number of instances is refused.', default=1),
        name=option('str', 'Name for the router VMs; the platform chooses when omitted.'),
        hold=option('bool', 'Create the router VMs in the hold state instead of scheduling them.', default=False),
        attributes=option('dict', 'Additional VM template attributes for the instances; values hidden.', no_log=True)),
    'router_nic': dict(
        router_id=option('int', 'Existing router ID.', required=True),
        nic_id=option('int', 'Existing router NIC ID. Otherwise the NIC is selected by network_id, and by ip when supplied.'),
        network_id=option('int', 'Network of the NIC, required for creation.'),
        ip=option('str', 'IPv4 address to request for the NIC.'),
        floating_ip=option('bool', 'Whether the address floats between the router instances.'),
        attributes=option('dict', 'Additional scalar NIC fields; no implicit replacement.', no_log=True),
        state=option('str', 'Add or remove the NIC. This also changes the running router instances.',
                     default='present', choices=['present', 'absent'])),
    'image_upload': dict(
        wait_timeout=option('float', 'Finite positive budget in seconds for observing the registered image. '
                            'Each transfer request is bounded by O(timeout) instead.', default=300),
        src=option('path', 'Image file on the host that runs the module, normally the controller with a local connection.', required=True),
        name=option('str', 'New image name. An existing visible image with this exact name is left unchanged and nothing is uploaded.', required=True),
        datastore_id=option('int', 'Image datastore that receives the image.', required=True),
        image_type=option('str', 'Image type; use CDROM for ISO files.', default='OS', choices=['OS', 'CDROM', 'DATABLOCK']),
        attributes=option('dict', 'Additional image template attributes, such as DEV_PREFIX or DESCRIPTION; values hidden.', no_log=True),
        enforce_capacity=option('bool', 'Enforce datastore capacity when registering the image.', default=True),
        staging_dir=option('path', 'Server staging directory. Read from the datastore when omitted.'),
        upload_id=option('str', 'Resume an interrupted upload of the same file, using the upload_id returned by the failed task.'),
        chunk_size=option('int', 'MiB sent per request and held in memory, from 1 to 1024.', default=32),
        expected_state=option('str', 'Raw image state to wait for. '
                              'By default, waiting ends when the import finishes and fails if the image reports an error.')),
}


def options(kind):
    if kind in DAY2:
        return {**COMMON, **DAY2[kind]}
    if kind in SPECS:
        return dict(**COMMON, **IDENTITY, **EXTRAS.get(kind, {}))
    if kind in CHILDREN:
        result = dict(**COMMON, vm_id=option('int', 'Existing VM ID.', required=True),
                      item_id=option('int', 'Explicit existing disk/NIC/snapshot/schedule ID.'),
                      state=option('str', 'Desired child state. Restore is an always-changing action requiring wait=false.',
                                   default='present', choices=['present', 'absent', 'restored'] if 'snapshot' in kind else ['present', 'absent']))
        result.update(CHILDREN[kind])
        return result
    return dict(**COMMON, **ADMIN[kind])


def strip_descriptions(item):
    result = {field: value for field, value in item.items() if field != 'description'}
    if 'options' in result:
        result['options'] = {key: strip_descriptions(value) for key, value in result['options'].items()}
    return result


def main(kind):
    spec = {key: strip_descriptions(item) for key, item in options(kind).items()}
    spec.update(connection_argument_spec())
    required = [['username', 'token']]
    if kind in SPECS:
        required.append(['resource_id', 'name'])
    module = AnsibleModule(argument_spec=spec, required_one_of=required, required_together=[['username', 'password']],
                           mutually_exclusive=[['username', 'token'], ['password', 'token']], supports_check_mode=True)
    params = release_common_values(module)
    try:
        client = ManifoldClient(**{key: params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        if kind in SPECS:
            operation = ResourceOperation(client, params, kind, module.check_mode)
        elif kind in CHILDREN:
            operation = ChildOperation(client, params, kind, module.check_mode)
        elif kind == 'image_upload':
            operation = ImageUploadOperation(client, params, module.check_mode)
        elif kind in OPERATIONS:
            operation = OPERATIONS[kind](client, params, module.check_mode)
        elif kind == 'acl':
            operation = ACLOperation(client, params, module.check_mode)
        else:
            operation = AdminOperation(client, params, kind, module.check_mode)
        result = operation.run()
    except OperationError as exc:
        module.fail_json(msg=str(exc), **exc.result)
    except ManifoldError as exc:
        module.fail_json(msg=str(exc), changed=False, submitted=False, outcome_unknown=False, completed=False)
    module.exit_json(**result)
