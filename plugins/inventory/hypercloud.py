# Copyright: HyperCloud Ansible contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# GNU General Public License version 3 or later (see LICENSE).
"""Dynamic inventory for HyperCloud's Manifold API.

This plugin deliberately uses only the list endpoints exposed by HyperShell's
Get-CloudVM and Get-CloudHost commands.
"""

from __future__ import absolute_import, division, print_function

DOCUMENTATION = r'''
name: hypercloud
version_added: "0.1.0"
short_description: Build inventory from HyperCloud Manifold hosts and instances
description:
  - Queries the HyperCloud Manifold instance and host list endpoints used by
    HyperShell's C(Get-CloudVM) and C(Get-CloudHost) commands.
  - Redacts sensitive fields before exporting or caching records.
  - Uses endpoint-scoped stable IDs by default; O(hostname_format=name) retains name-based inventory.
  - Adds VMs to C(hypercloud_vms), physical hosts to C(hypercloud_hosts), and
    creates state groups such as C(hypercloud_vm_state_active).
extends_documentation_fragment:
  - constructed
  - inventory_cache
options:
  plugin:
    description: Token that ensures this is the correct inventory plugin.
    required: true
    choices: [hypercloud.ansible.hypercloud]
  api_url:
    description: HTTPS server URL, without C(/manifold-api).
    required: true
    type: str
    env:
      - name: HYPERCLOUD_URL
  username:
    description: Login username. Required with C(password) unless C(token) is used.
    type: str
    env:
      - name: HYPERCLOUD_USERNAME
  password:
    description: Login password.
    type: str
    env:
      - name: HYPERCLOUD_PASSWORD
  token:
    description: Existing Manifold token. Mutually exclusive with login credentials.
    type: str
    env:
      - name: HYPERCLOUD_TOKEN
  validate_certs:
    description: Validate the server TLS certificate.
    type: bool
    default: true
  timeout:
    description: HTTP request timeout, in seconds.
    type: int
    default: 30
  include_vms:
    description: Include VM instances.
    type: bool
    default: true
  include_hosts:
    description: Include HyperCloud hosts.
    type: bool
    default: true
  hostname_format:
    description: Stable endpoint/type/ID names, or legacy display names with deterministic collision suffixes.
    type: str
    choices: [id, name]
    default: id
    version_added: "0.5.0"
  address_fields:
    description: Ordered raw-record dotted paths used for ansible_host. Compose can override the selected address.
    type: list
    elements: str
    default: [ansible_host, ip, ipv4, ip_address, address, primary_ip, private_ip, public_ip, nic, nics, network, template.nic]
    version_added: "0.5.0"
  include_fields:
    description: Optional raw-record dotted-path allowlist; id/name are always kept and sensitive fields always removed.
    type: list
    elements: str
    default: []
    version_added: "0.5.0"
  exclude_fields:
    description: Additional raw-record dotted paths to remove before export/cache; cannot remove id/name.
    type: list
    elements: str
    default: []
    version_added: "0.5.0"
  vm_filters:
    description: Exact raw-record dotted-path filters, AND across keys and OR across supplied lists; applied client-side.
    type: dict
    default: {}
    version_added: "0.5.0"
  host_filters:
    description: Host equivalents of O(vm_filters). Missing fields do not match.
    type: dict
    default: {}
    version_added: "0.5.0"
  strict:
    description: Fail on malformed records, missing IDs, and invalid constructed expressions rather than skipping them.
    type: bool
    default: false
author:
  - HyperCloud Ansible contributors (!UNKNOWN)
'''


from collections import Counter
import os
import re

from ansible.errors import AnsibleParserError
from ansible.plugins.inventory import BaseInventoryPlugin, Constructable, Cacheable

from ansible_collections.hypercloud.ansible.plugins.module_utils.client import ManifoldClient
from ansible_collections.hypercloud.ansible.plugins.module_utils.exceptions import ManifoldError
from ansible_collections.hypercloud.ansible.plugins.module_utils.inventory_data import (
    MISSING, cache_key, endpoint_key, field, project, redact, selected, stable_name, validate_policy,
)


def safe_group(value):
    """Return an Ansible group-safe representation of an API value."""
    value = re.sub(r'[^A-Za-z0-9_]', '_', str(value).strip()).strip('_')
    return value.lower() or 'unknown'


def scalar_fields(value, prefix=''):
    """Flatten scalar fields without turning API dictionaries/lists into strings."""
    result = {}
    if not isinstance(value, dict):
        return result
    for key, item in value.items():
        name = prefix + safe_group(key)
        if isinstance(item, (str, int, float, bool)) or item is None:
            result[name] = item
        elif isinstance(item, dict):
            result.update(scalar_fields(item, name + '_'))
    return result


def _ip_from_value(value):
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for key in ('ip', 'ipv4', 'address', 'ip_address'):
            found = _ip_from_value(value.get(key))
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _ip_from_value(item)
            if found:
                return found
    return None


def connection_address(item):
    """Find a likely management address without guessing from arbitrary strings."""
    for key in ('ansible_host', 'ip', 'ipv4', 'ip_address', 'address',
                'primary_ip', 'private_ip', 'public_ip', 'nic', 'nics', 'network'):
        found = _ip_from_value(item.get(key))
        if found:
            return found
    return None


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = 'hypercloud.ansible.hypercloud'

    def verify_file(self, path):
        return super(InventoryModule, self).verify_file(path) and path.endswith(('.yml', '.yaml'))

    def parse(self, inventory, loader, path, cache=True):
        super(InventoryModule, self).parse(inventory, loader, path, cache)
        self._read_config_data(path)
        api_url = self.get_option('api_url')
        username, password, token = (self.get_option(option) for option in ('username', 'password', 'token'))
        try:
            client = ManifoldClient(api_url, username, password, token, self.get_option('validate_certs'), self.get_option('timeout'))
            self.endpoint = endpoint_key(api_url)
            policy = {name: self.get_option(name) for name in
                      ('include_vms', 'include_hosts', 'include_fields', 'exclude_fields', 'vm_filters', 'host_filters', 'validate_certs')}
            validate_policy(policy, self.get_option('address_fields'))
            policy['source_path'] = os.path.realpath(path)
            policy['schema'] = 1
            key = cache_key(self.get_cache_key(path), api_url, username, token, policy)
            use_cache = self.get_option('cache')
            records = None
            if use_cache and cache:
                try:
                    cached = self._cache[key]
                    if self._valid_cache(cached):
                        records = {kind: [project(item, self.get_option('include_fields'), self.get_option('exclude_fields'))
                                          for item in cached[kind]] for kind in ('vm', 'host')}
                except KeyError:
                    pass
            if records is None:
                records = self._read_records(client)
                if use_cache:
                    self._cache[key] = dict(schema=1, **records)
            self._populate(records)
        except ManifoldError as exc:
            raise AnsibleParserError(str(exc)) from exc

    @staticmethod
    def _valid_cache(cached):
        if not isinstance(cached, dict) or cached.get('schema') != 1:
            return False
        for kind in ('vm', 'host'):
            records = cached.get(kind)
            if not isinstance(records, list):
                return False
            ids = [record.get('id') for record in records if isinstance(record, dict)]
            if (len(ids) != len(records) or any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in ids)
                    or len(ids) != len(set(ids))):
                return False
        return True

    def _read_records(self, client):
        result = {'vm': [], 'host': []}
        for kind, enabled, route, envelope in (('vm', 'include_vms', 'instance', 'instances'), ('host', 'include_hosts', 'host', 'hosts')):
            if not self.get_option(enabled):
                continue
            records = client.collection('/v2/cloud/' + route, envelope)
            seen = set()
            for record in records:
                if not isinstance(record, dict) or not isinstance(record.get('id'), int) or isinstance(record.get('id'), bool) or record['id'] < 0:
                    if self.get_option('strict'):
                        raise AnsibleParserError('HyperCloud ' + kind + ' has no nonnegative integer ID')
                    continue
                if record['id'] in seen:
                    raise AnsibleParserError('Duplicate HyperCloud ' + kind + ' ID in API response')
                seen.add(record['id'])
                clean = redact(record)
                if selected(clean, self.get_option(kind + '_filters')):
                    result[kind].append(project(clean, self.get_option('include_fields'), self.get_option('exclude_fields')))
        return result

    def _populate(self, records):
        counts = Counter(str(record.get('name')) for items in records.values() for record in items if record.get('name'))
        for kind in ('vm', 'host'):
            if not self.get_option('include_' + ('vms' if kind == 'vm' else 'hosts')):
                continue
            self.inventory.add_group('hypercloud_' + kind + 's')
            for record in sorted(records[kind], key=lambda item: item['id']):
                identifier = record['id']
                uid = '{}:{}:{}'.format(self.endpoint, kind, identifier)
                hostname = stable_name(self.endpoint, kind, identifier)
                if self.get_option('hostname_format') == 'name' and record.get('name'):
                    hostname = str(record['name'])
                    if counts[hostname] > 1:
                        hostname += '__' + stable_name(self.endpoint, kind, identifier)
                    existing = self.inventory.get_host(hostname)
                    if existing is not None and existing.get_vars().get('hypercloud_inventory_uid') != uid:
                        hostname += '__' + stable_name(self.endpoint, kind, identifier)
                existing = self.inventory.get_host(hostname)
                if existing is not None and existing.get_vars().get('hypercloud_inventory_uid') != uid:
                    raise AnsibleParserError('Inventory hostname collides with a different identity: ' + hostname)
                self.inventory.add_host(hostname, group='hypercloud_' + kind + 's')
                self.inventory.set_variable(hostname, 'hypercloud_inventory_uid', uid)
                self.inventory.set_variable(hostname, 'hypercloud_endpoint', self.endpoint)
                self.inventory.set_variable(hostname, 'hypercloud_' + kind, record)
                for name, value in scalar_fields(record, 'hypercloud_' + kind + '_').items():
                    self.inventory.set_variable(hostname, name, value)
                for path in self.get_option('address_fields'):
                    value = field(record, path)
                    address = _ip_from_value(value) if value is not MISSING else None
                    if address:
                        self.inventory.set_variable(hostname, 'ansible_host', address)
                        break
                for name in ('state', 'lcm_state', 'cluster_id', 'datacenter_id', 'host_id'):
                    if record.get(name) is not None:
                        group = 'hypercloud_{}_{}_{}'.format(kind, safe_group(name), safe_group(record[name]))
                        self.inventory.add_group(group)
                        self.inventory.add_host(hostname, group=group)
                variables = self.inventory.get_host(hostname).get_vars()
                strict = self.get_option('strict')
                self._set_composite_vars(self.get_option('compose'), variables, hostname, strict=strict)
                variables = self.inventory.get_host(hostname).get_vars()
                self._add_host_to_composed_groups(self.get_option('groups'), variables, hostname, strict=strict)
                self._add_host_to_keyed_groups(self.get_option('keyed_groups'), variables, hostname, strict=strict)
