# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Public argument contracts for the focused Phase 4 modules."""
from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.operations import OperationError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resource_crud import ResourceOperation, SPECS
from ansible_collections.hypercloud.ansible.plugins.module_utils.vm_children import ChildOperation
from ansible_collections.hypercloud.ansible.plugins.module_utils.administration import AdminOperation, ACLOperation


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
EXTRAS = {
    'template': dict(source_id=option('int', 'Source template to clone only when creating.'),
                     disk_copy=option('bool', 'Clone backing disks when cloning a template.', default=False)),
    'image': dict(source_id=option('int', 'Source image to clone only when creating.'),
                  datastore_id=option('int', 'Required import datastore, or optional clone destination datastore.'),
                  enforce_capacity=option('bool', 'Enforce capacity during image import.', default=True),
                  persistent=option('bool', 'Reconcile the image persistence flag through its dedicated endpoint.')),
    'network': dict(cluster_id=option('int', 'Creation-only network cluster ID.')),
    'security_group': dict(source_id=option('int', 'Source security group to clone only when creating.'),
                           commit=option('bool', 'Commit updates to associated instances and observe propagation queues.', default=False)),
    'vm_group': dict(roles=option('list', 'Roles to manage; ROLE vectors are sent in the order given.', elements='dict', options=dict(
                         name=option('str', 'Role name.', required=True),
                         policy=option('str', 'Placement policy among the role\'s VMs.', choices=['none', 'affined', 'anti_affined']),
                         host_affined=option('list', 'Host IDs the role must run on.', elements='int'),
                         host_anti_affined=option('list', 'Host IDs the role must avoid.', elements='int'))),
                     affined=option('list', 'Role names that must be placed together.', elements='str'),
                     anti_affined=option('list', 'Role names that must be placed apart.', elements='str')),
    'marketplace_app': dict(market_id=option('int', 'Parent marketplace ID for creation; existing parent is read and validated.')),
    'user': dict(target_password=option('str', 'New user password, distinct from the API login password.', no_log=True),
                 auth_driver=option('str', 'Creation-only authentication driver; defaults to core when creating.'),
                 group_ids=option('list', 'Creation-only group IDs; use user_group for existing memberships.', elements='int'),
                 enabled=option('bool', 'Desired user enabled flag.'),
                 update_password=option('str', 'on_create preserves existing opaque credentials; always explicitly rotates on every invocation.',
                                        default='on_create', choices=['on_create', 'always'])),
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
TARGETS = ['vm', 'template', 'image', 'network', 'security_group', 'router', 'marketplace', 'marketplace_app']
ADMIN = {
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
                                    default='present', choices=['present', 'absent'])),
    'acl': dict(user=option('int', 'API-encoded 64-bit principal field; not a plain user ID.', required=True),
                resource=option('int', 'API-encoded 64-bit resource field; not a plain resource ID.', required=True),
                rights=option('int', 'API-encoded rights bitmask.', required=True),
                zone=option('int', 'Optional encoded zone selector; omission matches any zone and ambiguous matches fail.'),
                state=option('str', 'Ensure ACL tuple existence/absence.', default='present', choices=['present', 'absent'])),
}


def options(kind):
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
    try:
        client = ManifoldClient(**{key: module.params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        if kind in SPECS:
            operation = ResourceOperation(client, module.params, kind, module.check_mode)
        elif kind in CHILDREN:
            operation = ChildOperation(client, module.params, kind, module.check_mode)
        elif kind == 'acl':
            operation = ACLOperation(client, module.params, module.check_mode)
        else:
            operation = AdminOperation(client, module.params, kind, module.check_mode)
        result = operation.run()
    except OperationError as exc:
        module.fail_json(msg=str(exc), **exc.result)
    except ManifoldError as exc:
        module.fail_json(msg=str(exc), changed=False, submitted=False, outcome_unknown=False, completed=False)
    module.exit_json(**result)
