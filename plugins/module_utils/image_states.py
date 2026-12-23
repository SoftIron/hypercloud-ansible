# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Numeric image states and types reported by the OpenNebula-compatible v2 backend."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


STATES = ('init', 'ready', 'used', 'disabled', 'locked', 'error', 'clone', 'delete', 'used_pers', 'locked_used', 'locked_used_pers')
TYPES = ('OS', 'CDROM', 'DATABLOCK')
BUSY = frozenset(('init', 'locked', 'locked_used', 'locked_used_pers'))
ENABLED = frozenset(('ready', 'used', 'clone', 'used_pers'))


def decode(value, names, label):
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < len(names):
        return names[value]
    if isinstance(value, str):
        if value.isdigit() and int(value) < len(names):
            return names[int(value)]
        for name in names:
            if value.lower() == name.lower():
                return name
    raise ManifoldError('Image {} {!r} is not recognized'.format(label, value))


def image_state(record):
    return decode(record.get('state'), STATES, 'state')


def image_type(record):
    return decode(record.get('type'), TYPES, 'type')
