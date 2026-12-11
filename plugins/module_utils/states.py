# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Named v2 states verified against SoftIron/manifold-api ef6f41abd530f0c5f02e295fb733a0cc6c85389f.

See docs/api_compatibility.md for source links and the legacy poweroff alias.
"""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


INSTANCE_STATES = frozenset((
    'init', 'pending', 'hold', 'active', 'stopped', 'suspended', 'done', 'off',
    'undeployed', 'cloning', 'cloning_failed',
))
LCM_STATES = frozenset((
    'init', 'prolog', 'boot', 'running', 'migrate', 'save_stop', 'save_suspend',
    'save_migrate', 'prolog_migrate', 'prolog_resume', 'epilog_stop', 'epilog',
    'shutdown', 'cleanup_resubmit', 'unknown', 'hotplug', 'shutdown_poweroff',
    'boot_unknown', 'boot_poweroff', 'boot_suspended', 'boot_stopped',
    'cleanup_delete', 'hotplug_snapshot', 'hotplug_nic', 'hotplug_saveas',
    'hotplug_saveas_poweroff', 'hotplug_saveas_suspended', 'shutdown_undeploy',
    'epilog_undeploy', 'prolog_undeploy', 'boot_undeploy', 'hotplug_prolog_poweroff',
    'hotplug_epilog_poweroff', 'boot_migrate', 'boot_failure', 'boot_migrate_failure',
    'prolog_migrate_failure', 'prolog_failure', 'epilog_failure', 'epilog_stop_failure',
    'epilog_undeploy_failure', 'prolog_migrate_poweroff', 'prolog_migrate_poweroff_failure',
    'prolog_migrate_suspend', 'prolog_migrate_suspend_failure', 'boot_undeploy_failure',
    'boot_stopped_failure', 'prolog_resume_failure', 'prolog_undeploy_failure',
    'disk_snapshot_poweroff', 'disk_snapshot_revert_poweroff', 'disk_snapshot_delete_poweroff',
    'disk_snapshot_suspend', 'disk_snapshot_revert_suspended', 'disk_snapshot_delete_suspended',
    'disk_snapshot', 'disk_snapshot_delete', 'prolog_migrate_unknown', 'prolog_migrate_unknown_failure',
))


def classify(vm):
    """Return stable, transitional, or fail closed on failed/unsupported states."""
    state, lcm = vm.get('state'), vm.get('lcm_state')
    if not isinstance(state, str) or not isinstance(lcm, str):
        raise ManifoldError('Power management requires named string state and lcm_state fields')
    state, lcm = state.lower(), lcm.lower()
    if state == 'poweroff':
        state = 'off'
    if state not in INSTANCE_STATES or lcm not in LCM_STATES:
        raise ManifoldError('VM has an unsupported state or lcm_state; refusing a power action')
    if state in ('done', 'cloning_failed') or lcm == 'unknown' or lcm.endswith('_failure'):
        raise ManifoldError('VM reached a failed, unknown, or terminal lifecycle state')
    if state == 'active' and lcm == 'running':
        return 'running'
    if lcm == 'init' and state in ('off', 'stopped', 'suspended', 'undeployed', 'hold'):
        return state
    return 'transitional'


def reached(current, desired):
    return current == {'running': 'running', 'poweredoff': 'off', 'stopped': 'stopped'}.get(desired)


def action_for(current, desired, force=False):
    if reached(current, desired):
        return None
    if desired == 'running' and current not in ('off', 'stopped', 'suspended', 'undeployed'):
        raise ManifoldError('Starting requires an off, stopped, suspended, or undeployed VM')
    if desired in ('poweredoff', 'stopped', 'rebooted') and current != 'running':
        raise ManifoldError('Requested power action requires a running VM')
    action = {'running': 'resume', 'poweredoff': 'poweroff', 'stopped': 'stop', 'rebooted': 'reboot'}[desired]
    return action + '-hard' if force else action
