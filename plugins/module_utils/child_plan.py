# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan additive NIC and disk reconciliation for an existing VM.

Desired NICs/disks are matched to existing ones; missing ones are attached, missing
security groups added, and disks grown. Nothing is ever detached or shrunk, and
attributes that cannot change in place are reported instead of replaced.
"""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.template_data import observed, render

IMMUTABLE_NIC = ('IP', 'MODEL', 'METHOD')


def _records(template, key):
    records = template.get(key) or []
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list) or any(not isinstance(item, dict) for item in records):
        raise ManifoldError('VM template does not expose a usable ' + key + ' list')
    return records


def _identifier(record, *keys):
    for key in keys:
        value = record.get(key)
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number >= 0:
            return number
    raise ManifoldError('Existing child has no usable ID')


def _number(value):
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _groups(value):
    return {int(part) for part in str(value or '').replace(' ', '').split(',') if part.isdigit()}


def plan(vm_id, template, nics, disks):
    root = '/v2/cloud/instance/{}'.format(vm_id)
    steps = []
    claimed = set()
    existing_nics = _records(template, 'nic') if nics else []
    for want in nics:
        found = None
        for record in existing_nics:
            identifier = _identifier(record, 'nic_id', 'id')
            seen = observed(record)
            if identifier in claimed or _number(seen.get('NETWORK_ID')) != _number(want['NETWORK_ID']):
                continue
            if 'MAC' in want and str(seen.get('MAC', '')).lower() != want['MAC'].lower():
                continue
            found = identifier, seen
            break
        if found is None:
            steps.append(dict(action='nic_attach', method='POST', path=root + '/nic', body={'nic': render(want)}))
            continue
        identifier, seen = found
        claimed.add(identifier)
        for key in IMMUTABLE_NIC:
            if key in want and key in seen and str(seen[key]).lower() != want[key].lower():
                raise ManifoldError('NIC {} on network {} has a different {}; it cannot change in place, use vm_nic to replace it'.format(
                    identifier, want['NETWORK_ID'], key.lower()))
        have = _groups(seen.get('SECURITY_GROUPS'))
        for group in sorted(_groups(want.get('SECURITY_GROUPS')) - have):
            steps.append(dict(action='nic_security_group', method='POST',
                              path='{}/nic/{}/security-group/{}'.format(root, identifier, group), body=None))
    taken = set()
    existing_disks = _records(template, 'disk') if disks else []
    for want in disks:
        if 'TARGET' not in want and 'IMAGE_ID' not in want:
            raise ManifoldError('Reconciling an existing VM requires each disk to set target or image_id so it can be matched')
        found = None
        for record in existing_disks:
            identifier = _identifier(record, 'disk_id', 'id')
            seen = observed(record)
            if identifier in taken:
                continue
            if 'TARGET' in want:
                if str(seen.get('TARGET', '')) != want['TARGET']:
                    continue
            elif _number(seen.get('IMAGE_ID')) != _number(want['IMAGE_ID']):
                continue
            found = identifier, seen
            break
        if found is None:
            if 'IMAGE_ID' not in want and 'SIZE' not in want:
                raise ManifoldError('Disk attachment requires image_id or size')
            steps.append(dict(action='disk_attach', method='POST', path=root + '/disk', body={'disk': render(want)}))
            continue
        identifier, seen = found
        taken.add(identifier)
        if 'IMAGE_ID' in want and 'IMAGE_ID' in seen and _number(seen['IMAGE_ID']) != _number(want['IMAGE_ID']):
            raise ManifoldError('Disk {} uses a different image; replacing it requires explicit detach and attach'.format(identifier))
        if 'SIZE' in want:
            current, target = _number(seen.get('SIZE')), _number(want['SIZE'])
            if current is None:
                raise ManifoldError('Disk {} size is not observable'.format(identifier))
            if target < current:
                raise ManifoldError('Disk {} cannot shrink from {} to {} MiB'.format(identifier, current, target))
            if target > current:
                steps.append(dict(action='disk_resize', method='PATCH', path='{}/disk/{}/size'.format(root, identifier),
                                  body={'size': target}))
    return steps
