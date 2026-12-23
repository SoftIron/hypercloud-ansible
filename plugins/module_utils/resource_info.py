# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Common boundary for prerequisite discovery modules."""
from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.resources import resource_records, scoped


USER_SECRET_FIELDS = frozenset(('password', 'login_token', 'token_password', 'rados_gw_access_key', 'rados_gw_secret_key', 'template_text'))


def safe_user(value):
    if isinstance(value, dict):
        return {key: safe_user(item) for key, item in value.items() if key.lower() not in USER_SECRET_FIELDS}
    if isinstance(value, list):
        return [safe_user(item) for item in value]
    return value


# These records have no owner or group.
UNOWNED = ('cluster', 'datacenter', 'zone')


def system_main():
    module = AnsibleModule(argument_spec=connection_argument_spec(), required_one_of=[['username', 'token']],
                           required_together=[['username', 'password']],
                           mutually_exclusive=[['username', 'token'], ['password', 'token']], supports_check_mode=True)
    try:
        client = ManifoldClient(**{key: module.params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        payload = client.request('/v2/cloud/system/version')
        version = payload.get('version') if isinstance(payload, dict) else None
        if not isinstance(version, str) or not version:
            raise ManifoldError('Unexpected Manifold response: expected version')
    except ManifoldError as exc:
        result = dict(msg=str(exc), changed=False)
        if exc.status is not None:
            result['status'] = exc.status
        module.fail_json(**result)
    module.exit_json(changed=False, version=version)


def main(kind):
    identifier = kind + '_id' if kind in ('template', 'network', 'image', 'datastore') else 'resource_id'
    module = AnsibleModule(
        argument_spec=dict(**connection_argument_spec(), **{
            identifier: dict(type='int'), 'name': dict(type='str'),
        }, **({} if kind in UNOWNED else dict(user_id=dict(type='int'), group_id=dict(type='int')))),
        required_one_of=[['username', 'token']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token'], [identifier, 'name']],
        supports_check_mode=True,
    )
    params = module.params
    for key in (identifier, 'user_id', 'group_id'):
        if params.get(key) is not None and params[key] < 0:
            module.fail_json(msg=key + ' must be nonnegative')
    try:
        client = ManifoldClient(**{key: params[key] for key in connection_argument_spec()}, register_secret=module.no_log_values.add)
        records = resource_records(client, kind, params[identifier])
        records = scoped(records, params['name'], params.get('user_id'), params.get('group_id'))
    except ManifoldError as exc:
        result = dict(msg=str(exc), changed=False)
        if exc.status is not None:
            result['status'] = exc.status
        module.fail_json(**result)
    if kind == 'user':
        records = [safe_user(record) for record in records]
    module.exit_json(changed=False, **{kind + 's': records})
