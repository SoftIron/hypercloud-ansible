# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure inventory identity, projection, filtering, and credential removal."""
import copy
import hashlib
import json
import math
import re
from urllib.parse import urlsplit

from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


MISSING = object()
SENSITIVE = ('password', 'passwd', 'passphrase', 'secret', 'token', 'private_key', 'access_key',
             'credential', 'authorization', 'cookie', 'start_script', 'user_data', 'privatekey', 'accesskey')


def redact(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            normalized = re.sub(r'[^a-z0-9]+', '_', key.lower())
            if normalized == 'template_text' or normalized.endswith('context') or any(word in normalized for word in SENSITIVE):
                continue
            result[key] = redact(item)
        return result
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def field(record, path):
    value = record
    for key in path.split('.'):
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and key.isdigit() and int(key) < len(value):
            value = value[int(key)]
        else:
            return MISSING
    return value


def project(record, include=None, exclude=None):
    clean = redact(record)
    result = clean
    if include:
        result = {key: clean[key] for key in ('id', 'name') if key in clean}
        for path in include:
            parts = path.split('.')
            value = field(clean, path)
            if value is MISSING:
                continue
            current = result
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                if not isinstance(current[part], dict):
                    raise ManifoldError('include_fields paths must not overlap incompatible structures')
                current = current[part]
            current[parts[-1]] = copy.deepcopy(value)
    for path in exclude or []:
        parts = path.split('.')
        if parts[0] in ('id', 'name'):
            raise ManifoldError('id and name cannot be excluded from inventory records')
        current = result
        for part in parts[:-1]:
            current = current.get(part, {}) if isinstance(current, dict) else {}
        if isinstance(current, dict):
            current.pop(parts[-1], None)
    return result


def equal(actual, expected):
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual is expected
    if actual == expected:
        return True
    numeric = isinstance(actual, (int, float)) and isinstance(expected, str)
    numeric = numeric or (isinstance(expected, (int, float)) and isinstance(actual, str))
    return numeric and str(actual) == str(expected)


def selected(record, filters):
    for path, expected in filters.items():
        actual = field(record, path)
        values = expected if isinstance(expected, list) else [expected]
        if actual is MISSING or not any(equal(actual, value) for value in values):
            return False
    return True


def endpoint_key(api_url):
    parsed = urlsplit(api_url)
    canonical = json.dumps([parsed.hostname.lower(), parsed.port or 443], separators=(',', ':'))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def stable_name(endpoint, kind, identifier):
    return 'hc_{}_{}_{}'.format(endpoint, kind, identifier)


def cache_key(source_key, api_url, username, token, policy):
    # Principal isolation without storing password material in a cache key.
    identity = ['username', username] if username else ['token', hashlib.sha256(token.encode()).hexdigest()]
    value = json.dumps([source_key, endpoint_key(api_url), identity, policy], sort_keys=True, separators=(',', ':'))
    return source_key + '_' + hashlib.sha256(value.encode()).hexdigest()


def validate_policy(policy, address_fields):
    for name in ('include_fields', 'exclude_fields'):
        for path in policy[name]:
            if not path or any(not part or part.isdigit() for part in path.split('.')):
                raise ManifoldError(name + ' requires dictionary paths; include/exclude list containers as a whole')
            if name == 'exclude_fields' and path.split('.')[0] in ('id', 'name'):
                raise ManifoldError('id and name cannot be excluded from inventory records')
    if any(not path or any(not part for part in path.split('.')) for path in address_fields):
        raise ManifoldError('address_fields requires nonempty dotted paths')
    for name in ('vm_filters', 'host_filters'):
        for path, value in policy[name].items():
            values = value if isinstance(value, list) else [value]
            if not isinstance(path, str) or not path or any(not part for part in path.split('.')):
                raise ManifoldError(name + ' requires nonempty dotted field names')
            invalid = any(item is not None and not isinstance(item, (str, bool, int, float)) for item in values)
            invalid = invalid or any(isinstance(item, float) and not math.isfinite(item) for item in values)
            if not values or invalid:
                raise ManifoldError(name + ' values must be scalars or nonempty lists of scalars')
