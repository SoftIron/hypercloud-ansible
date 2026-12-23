# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep free-form options hidden without masking unrelated results.

Ansible replaces every occurrence of a no_log value in the result, including digits
inside integers. An attribute such as SIZE: 10 would therefore hide resource ID 107.
"""
import re


HIDDEN = 'VALUE_SPECIFIED_IN_NO_LOG_PARAMETER'
FREE_FORM = ('attributes', 'args', 'context', 'metadata')


def leaves(value):
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        return {leaf for item in value for leaf in leaves(item)}
    return set() if value is None else {str(value)}


def maskable(value):
    """Short words and numbers are too common in results to be masked, and too weak to be credentials."""
    text = str(value)
    return len(text) >= (8 if re.fullmatch(r'-?[0-9.]+', text) else 4)


def release_common_values(module):
    """Return the original parameters after hiding free-form options from the reported invocation."""
    params = module.params
    names = [name for name in FREE_FORM if params.get(name) is not None and module.argument_spec[name].get('no_log')]
    credentials = {leaf for name, spec in module.argument_spec.items() if spec.get('no_log') and name not in names for leaf in leaves(params.get(name))}
    common = {leaf for name in names for leaf in leaves(params[name]) if not maskable(leaf)}
    module.no_log_values.difference_update(common - credentials)
    module.params = dict(params, **{name: HIDDEN for name in names})
    return params
