# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared implementation for collection and legacy VM module entry points."""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.hypercloud.ansible.plugins.module_utils.arguments import connection_argument_spec
from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


def select_action(module, vm):
    desired = module.params['state']
    state = str(vm.get('state', '')).lower()
    lcm = str(vm.get('lcm_state', '')).lower()
    running = state == 'active' and lcm == 'running'
    reached = {'running': running, 'poweredoff': state == 'poweroff', 'stopped': state == 'stopped'}
    if reached.get(desired, False):
        return None
    # Only submit from known stable states. Do not duplicate in-flight actions.
    stable = state in ('poweroff', 'stopped', 'suspended', 'undeployed') or running
    if not stable:
        module.fail_json(msg='VM is in an unsupported or transitional state (state={}, lcm_state={}); retry after it settles.'.format(state, lcm))
    if desired in ('poweredoff', 'stopped', 'rebooted') and not running:
        module.fail_json(msg='Requested {} requires a running VM; current state is {}.'.format(desired, state))
    action = {'running': 'resume', 'poweredoff': 'poweroff', 'stopped': 'stop', 'rebooted': 'reboot'}[desired]
    return action + '-hard' if module.params['force'] else action


def main():
    module = AnsibleModule(
        argument_spec=dict(
            **connection_argument_spec(),
            vm_id=dict(type='int'), name=dict(type='str'),
            state=dict(type='str', default='info', choices=['info', 'running', 'poweredoff', 'stopped', 'rebooted']),
            force=dict(type='bool', default=False),
        ),
        required_one_of=[['username', 'token']], required_together=[['username', 'password']],
        mutually_exclusive=[['username', 'token'], ['password', 'token'], ['vm_id', 'name']],
        supports_check_mode=True,
    )
    params = module.params
    if params['timeout'] <= 0 or (params['vm_id'] is not None and params['vm_id'] < 0):
        module.fail_json(msg='timeout must be positive and vm_id must be nonnegative')
    if params['state'] != 'info' and params['vm_id'] is None:
        module.fail_json(msg='vm_id is required for power operations')
    if params['force'] and params['state'] not in ('poweredoff', 'rebooted'):
        module.fail_json(msg='force is only supported for poweredoff and rebooted')
    try:
        client = ManifoldClient(
            **{key: params[key] for key in connection_argument_spec()},
            register_secret=module.no_log_values.add,
        )
        if not client.token:
            client.login()
        vms = client.vms(params['vm_id'])
        if params['name'] is not None:
            vms = [vm for vm in vms if vm.get('name') == params['name']]
        action = select_action(module, vms[0]) if params['state'] != 'info' else None
        response = None
        if action and not module.check_mode:
            response = client.request('/v2/cloud/instance/{}/action'.format(params['vm_id']),
                                      method='PATCH', body={'action': action})
    except ManifoldError as exc:
        result = dict(msg=str(exc), changed=exc.changed)
        if exc.status is not None:
            result['status'] = exc.status
        module.fail_json(**result)
    module.exit_json(changed=action is not None, vms=vms, action=action, response=response)
