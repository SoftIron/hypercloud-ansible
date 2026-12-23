# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Resource envelopes and scoped identity matching for Manifold v2."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.envelopes import collection_records


RESOURCE_KEYS = {
    'template': ('template', 'template'),
    'network': ('network', 'networks'),
    'image': ('image', 'images'),
    'datastore': ('datastore', 'datastore'),
    'security_group': ('security_group', 'security_group'),
    'router': ('router', 'routers'),
    'marketplace': ('market', 'market'),
    'marketplace_app': ('application', 'applications'),
    'user': ('user', 'users'),
    'group': ('group', 'groups'),
    'host': ('host', 'hosts'),
    'cluster': ('cluster', 'cluster'),
    'datacenter': ('datacenter', 'datacenters'),
    'zone': ('zone', 'zones'),
    'vm_group': ('instance_group', 'instance_groups'),
}


RESOURCE_PATHS = {'security_group': 'security-group', 'vm_group': 'instance-group', 'marketplace': 'market', 'marketplace_app': 'market/app'}


# Security groups name these routes differently from every other v2 resource.
ACTION_ROUTES = {'security_group': {'name': 'rename', 'ownership': 'chown', 'permissions': 'chmod'}}


def action_route(kind, action):
    return ACTION_ROUTES.get(kind, {}).get(action, action)


def in_scope(record, user_id=None, group_id=None):
    def matches(field, alias, expected):
        if expected is None:
            return True
        actual = record.get(field, record.get(alias))
        return actual is not None and str(actual) == str(expected)
    return matches('user_id', 'uid', user_id) and matches('group_id', 'gid', group_id)


def scoped(records, name=None, user_id=None, group_id=None):
    return [record for record in records if (name is None or record.get('name') == name)
            and in_scope(record, user_id, group_id)]


def unique_vm(records, name, user_id=None, group_id=None):
    records = scoped(records, name, user_id, group_id)
    live = [record for record in records if str(record.get('state', '')).lower() != 'done']
    if len(live) > 1:
        raise ManifoldError('VM name is ambiguous in the requested scope; specify vm_id or narrow user_id/group_id')
    return live[0] if live else None


def vm_group_record(record):
    """Add the published field names to a bare PascalCase instance-group record."""
    if 'ID' not in record:
        return record

    result = dict(record, id=record['ID'], name=record.get('Name'), uid=record.get('UID'), gid=record.get('GID'))
    permissions, lock = record.get('Permissions'), record.get('Lock')
    if isinstance(permissions, dict) and all(isinstance(value, int) for value in permissions.values()):
        # OwnerU, OwnerM, and OwnerA are the owner's use, manage, and admin rights.
        result['permissions'] = {subject.lower(): {right: bool(permissions[subject + right[0].upper()])
                                                   for right in ('use', 'manage', 'admin') if subject + right[0].upper() in permissions}
                                 for subject in ('Owner', 'Group', 'Other')}
    if isinstance(lock, dict) and isinstance(lock.get('Locked'), int):
        # Locked holds the numeric lock level; zero is unlocked.
        result['lock'] = dict(locked=bool(lock['Locked']), time=lock.get('Time'))
    return result


def resource_records(client, kind, identifier=None, deadline=None):
    single, multiple = RESOURCE_KEYS[kind]
    path = '/v2/cloud/' + RESOURCE_PATHS.get(kind, kind)
    if identifier is not None:
        path += '/' + str(identifier)
    payload = client.request(path, deadline=deadline)
    key = single if identifier is not None else multiple
    value = payload.get(key) if isinstance(payload, dict) else None
    if identifier is not None and isinstance(value, dict):
        return [value]
    if identifier is not None and kind == 'vm_group' and isinstance(payload, dict) and ('ID' in payload or 'id' in payload):
        # Live quirk: the instance-group endpoint returns the record bare, without its envelope.
        return [vm_group_record(payload)]
    if identifier is None:
        records = collection_records(payload, key)
        if all(isinstance(item, dict) for item in records):
            return [vm_group_record(item) for item in records] if kind == 'vm_group' else records
    raise ManifoldError('Unexpected Manifold response: expected {} {}'.format(kind, 'object' if identifier is not None else 'list'))
