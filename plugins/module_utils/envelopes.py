# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Validate v2 list envelopes without silently accepting incomplete pages."""
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError


def collection_records(payload, key):
    if not isinstance(payload, dict) or key not in payload or (payload[key] is not None and not isinstance(payload[key], list)):
        raise ManifoldError('Unexpected Manifold response: expected ' + key + ' list')
    records = payload[key] or []
    for metadata in (payload, payload.get('pagination') or {}, payload.get('meta') or {}):
        if not isinstance(metadata, dict):
            continue
        more = metadata.get('has_more') is True
        more = more or any(metadata.get(name) not in (None, '', False) for name in
                           ('next', 'next_page', 'next_cursor', 'next_token', 'continuation_token'))
        more = more or any(isinstance(metadata.get(name), int) and metadata[name] > len(records) for name in ('total', 'total_count'))
        if more:
            raise ManifoldError('List response indicates additional pages; pagination is not supported by the verified v2 contract')
    return records
