# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Normalize and serialize managed scalar/vector template subsets."""
import json
import re

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.reconcile import scalar


def normalize(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', key) or key.upper() in result:
                raise ManifoldError('Template keys must be unique ASCII attribute names')
            result[key.upper()] = normalize(item)
        return result
    if isinstance(value, list):
        if not value or any(not isinstance(item, dict) for item in value):
            raise ManifoldError('Template vectors require a nonempty list of dictionaries; empty lists cannot clear unmanaged data')
        return [normalize(item) for item in value]
    return scalar(value)


def render(data, vector=False):
    def item(value):
        if isinstance(value, dict):
            return '[ ' + ', '.join(key + ' = ' + item(value[key]) for key in sorted(value)) + ' ]'
        return json.dumps(value, ensure_ascii=True)
    rows = []
    for key in sorted(data):
        values = data[key] if isinstance(data[key], list) else [data[key]]
        rows.extend(key + ' = ' + item(value) for value in values)
    return (', ' if vector else '\n').join(rows)


def observed(value):
    if isinstance(value, list):
        return [observed(item) for item in value]
    if isinstance(value, dict):
        result = {key.upper(): observed(item) for key, item in value.items() if key not in ('values', 'template_text') and item is not None}
        values = value.get('values', {})
        if isinstance(values, dict):
            result.update({key.upper(): observed(item) for key, item in values.items()})
        return result
    return scalar(value)


def resource_tree(record):
    result = observed(record)
    template = record.get('template')
    if template is None:
        template = record.get('Template')
    if isinstance(template, dict):
        result.update(observed(template))
    roles = record.get('roles')
    if roles is None and isinstance(record.get('Roles'), dict):
        # Live quirk: instance-group records are PascalCase, with Roles.Role vectors.
        roles = record['Roles'].get('Role')
        if isinstance(roles, dict):
            roles = [roles]
    if isinstance(roles, list) and roles:
        result['ROLE'] = [{key.upper(): scalar(value) for key, value in role.items()
                           if key.lower() != 'id' and value not in (None, '')} for role in roles if isinstance(role, dict)]
    if 'arpool' in record:
        result['AR'] = observed(record['arpool'] or [])
    for api_key, attribute in (('vnmad', 'VN_MAD'), ('vlanid', 'VLAN_ID'), ('vlanidautomatic', 'VLAN_ID_AUTOMATIC')):
        if api_key in record:
            result[attribute] = observed(record[api_key])
    # Some v2 resources expose attributes only through scalar template_text.
    for match in re.finditer(r'^\s*([A-Za-z][A-Za-z0-9_]*)\s*=\s*("(?:\\.|[^"\\])*"|[^\n,\[\]]+)\s*$',
                             record.get('template_text') or '', re.MULTILINE):
        raw = match.group(2).strip()
        if raw.startswith('"'):
            try:
                raw = json.loads(raw, strict=False)
            except ValueError:
                continue
        result.setdefault(match.group(1).upper(), raw)
    return result


def matches(actual, desired):
    if isinstance(desired, dict):
        return isinstance(actual, dict) and all(key in actual and matches(actual[key], value) for key, value in desired.items())
    if isinstance(desired, list):
        return isinstance(actual, list) and len(actual) == len(desired) and all(matches(a, b) for a, b in zip(actual, desired))
    if actual == desired:
        return True
    try:
        return float(actual) == float(desired)
    except (ValueError, TypeError):
        return False
