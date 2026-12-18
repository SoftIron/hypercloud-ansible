# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Managed field normalization and escaped Manifold template serialization."""
import base64
import json
import math
import re

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


RESERVED = frozenset(('NAME', 'CPU', 'VCPU', 'MEMORY', 'CONTEXT', 'DISK', 'NIC', 'TEMPLATE_ID',
                      'SCHED_REQUIREMENTS', 'SCHED_DS_REQUIREMENTS', 'HOLD', 'DISK_COPY'))


def scalar(value):
    if isinstance(value, bool):
        return 'YES' if value else 'NO'
    if isinstance(value, (str, int, float)) and (not isinstance(value, float) or math.isfinite(value)):
        return str(value)
    raise ManifoldError('Template values must be strings, booleans, or finite numbers')


def attributes(mapping):
    if not isinstance(mapping, dict):
        raise ManifoldError('Expected an API attribute dictionary')
    result = {key.upper(): scalar(value) for key, value in mapping.items()
              if key != 'values' and isinstance(value, (str, bool, int, float))}
    values = mapping.get('values', {})
    if not isinstance(values, dict):
        raise ManifoldError('Expected an API values dictionary')
    result.update({key.upper(): scalar(value) for key, value in values.items()})
    return result


def normalize(mapping, metadata=False):
    result = {}
    for key, value in (mapping or {}).items():
        if not isinstance(key, str):
            raise ManifoldError('Template attribute names must be strings')
        upper = key.upper()
        if not re.fullmatch(r'[A-Z][A-Z0-9_]*', upper) or upper in result or (metadata and upper in RESERVED):
            raise ManifoldError('Invalid, duplicated, or reserved template attribute name: ' + key)
        result[upper] = scalar(value)
    return result


def render(mapping):
    def value(item):
        if isinstance(item, dict):
            return '[ ' + ', '.join(key + ' = ' + value(item[key]) for key in sorted(item)) + ' ]'
        return json.dumps(scalar(item), ensure_ascii=True)
    return '\n'.join(key + ' = ' + value(mapping[key]) for key in sorted(mapping))


def desired_fields(params):
    fields = {key: params[key] for key in ('name', 'cpu', 'vcpu', 'memory') if params.get(key) is not None}
    metadata = normalize(params.get('metadata'), metadata=True)
    for argument, attribute in (('scheduling_requirements', 'SCHED_REQUIREMENTS'), ('datastore_requirements', 'SCHED_DS_REQUIREMENTS')):
        if params.get(argument) is not None:
            metadata[attribute] = params[argument]
    if metadata:
        fields['metadata'] = metadata
    context = normalize(params.get('context'))
    if params.get('ssh_public_key') is not None:
        if 'SSH_PUBLIC_KEY' in context and context['SSH_PUBLIC_KEY'] != params['ssh_public_key']:
            raise ManifoldError('ssh_public_key conflicts with context.SSH_PUBLIC_KEY')
        context['SSH_PUBLIC_KEY'] = params['ssh_public_key']
    if params.get('user_data') is not None:
        if 'START_SCRIPT_BASE64' in context:
            raise ManifoldError('user_data conflicts with context.START_SCRIPT_BASE64')
        context['START_SCRIPT_BASE64'] = base64.b64encode(params['user_data'].encode()).decode('ascii')
    if context:
        fields['context'] = context
    return fields


def observed(vm, desired):
    template = vm.get('template', {})
    if not isinstance(template, dict):
        raise ManifoldError('Expected an API VM template dictionary')
    result = {}
    for key in desired:
        if key == 'metadata':
            raw = attributes(vm.get('user_template', {}))
            result[key] = {item: raw.get(item) for item in desired[key]}
        elif key == 'context':
            raw = attributes(template.get('context', {}))
            result[key] = {item: raw.get(item) for item in desired[key]}
        elif key == 'name':
            result[key] = vm.get('name')
        else:
            actual = template.get(key)
            try:
                result[key] = float(actual) if key == 'cpu' else int(actual)
            except (TypeError, ValueError):
                result[key] = None
    return result


def context_satisfied(target, actual):
    """Whether an instantiated context vector honors one desired key.

    Two platform behaviors defeat exact comparison: "$NAME"-style expressions are
    resolved at instantiation (the stored value differs from the expression), and
    template-level keys such as NETWORK are consumed by the context renderer and
    dropped from the stored vector. Those keys are satisfied by resolution or
    absence; everything else still compares exactly.
    """
    if actual is None or (isinstance(target, str) and target.startswith('$')):
        return True
    return actual == target


def differences(vm, desired):
    current = observed(vm, desired)
    changed = {}
    for key, target in desired.items():
        actual = current[key]
        if key == 'context':
            same = all(context_satisfied(target[item], actual[item]) for item in target)
        else:
            same = math.isclose(actual, target, rel_tol=1e-6) if key == 'cpu' and actual is not None else actual == target
        if not same:
            changed[key] = target
    return current, changed


def redacted(fields):
    result = dict(fields)
    for key in ('metadata', 'context'):
        if key in result:
            result[key] = {item: '[REDACTED]' if value is not None else None for item, value in result[key].items()}
    return result


def summary(vm):
    if vm is None:
        return None
    result = {key: vm[key] for key in ('id', 'name', 'user_id', 'group_id', 'state', 'lcm_state') if key in vm}
    template = vm.get('template', {})
    if not isinstance(template, dict):
        template = {}
    result['template'] = {key: template[key] for key in ('cpu', 'vcpu', 'memory') if key in template}
    return result
