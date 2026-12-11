# HyperCloud dynamic inventory

For the complete installation and first-run sequence, start with
[Getting started](GettingStarted.md). This page describes the inventory options
in 0.5.0 and the migration from earlier releases.

## First run

Install the collection, export `HYPERCLOUD_URL`, and choose either
`HYPERCLOUD_USERNAME`/`HYPERCLOUD_PASSWORD` or `HYPERCLOUD_TOKEN`. Copy
`inventory_examples/quickstart.hypercloud.yml` to
`inventory_examples/local.hypercloud.yml` once, then edit the local copy:

```yaml
plugin: hypercloud.ansible.hypercloud
validate_certs: true
include_vms: true
include_hosts: false
hostname_format: id
```

Use `validate_certs: false` only for a trusted self-signed lab. Inventory reads
this literal setting independently of the examples' `hypercloud_validate_certs`
variable. The local source is ignored by Git and excluded from collection builds.

```sh
ansible-inventory -i inventory_examples/local.hypercloud.yml --graph
ansible-inventory -i inventory_examples/local.hypercloud.yml --list
ansible-playbook -i inventory_examples/local.hypercloud.yml examples/inventory_report.yml
```

VMs enter `hypercloud_vms`; physical hosts enter `hypercloud_hosts` when
`include_hosts: true`. The account needs read access for each enabled resource.
Built-in groups reflect returned state, lifecycle state, cluster, datacenter,
and host ID fields, for example `hypercloud_vm_state_active`.

## Stable identities and migration

**0.5.0 changes the default inventory hostname.** It is now
`hc_<endpoint digest>_vm_<id>` or `hc_<endpoint digest>_host_<id>`. The digest
represents the normalized API hostname and port; equivalent URL casing,
trailing slashes, and an explicit HTTPS port 443 do not change it.

The hostname stays stable after a rename or API list reorder. VM and physical
host IDs occupy separate namespaces, and identical numeric IDs at different
endpoints do not merge. ID zero is valid. Invalid IDs are skipped unless
`strict: true`; duplicate IDs in one API response fail rather than overwrite.

The original display name remains in `hypercloud_vm.name` or
`hypercloud_host.name`. `hypercloud_inventory_uid` identifies the endpoint,
record type, and ID, and `hypercloud_endpoint` exposes the endpoint digest.

To retain display-name inventory during migration:

```yaml
hostname_format: name
```

Unique names are retained. All duplicate names in an inventory response receive
an endpoint/type/ID suffix, independent of API order; a collision with an
existing host from another source also gets a suffix. Name mode changes
inventory identity after a rename and is a compatibility option, not the stable
identity mode. Migrate `host_vars`, limits, monitoring references, and static
host-specific groups when switching naming modes. Use `--graph` to obtain the
actual name before using `--host` or `--limit`.

The legacy `hypercloud_inventory` adapter remains available when
`ANSIBLE_INVENTORY_PLUGINS` points to this checkout's `inventory_plugins` folder.
It shares the same implementation and defaults; set `hostname_format: name`
explicitly to retain name-based inventory there too.

## Exported data and sensitive fields

`hypercloud_vm` and `hypercloud_host` now contain **sanitized** records. Scalar
fields are also exposed with a corresponding prefix, such as
`hypercloud_vm_id` and `hypercloud_vm_template_memory`.

Before exporting or caching, the plugin recursively removes known credential
keys, tokens, authorization/cookie data, private/access keys, passwords,
startup-script/user-data fields, all context containers, and raw
`template_text`. Removed API fields are unavailable to `include_fields` and `compose`. This changes access to sensitive fields exported by older versions.

Custom metadata can contain secrets under names the plugin cannot recognize.
For stricter minimization, use an allowlist:

```yaml
include_fields:
  - state
  - lcm_state
  - template.nic
  - template.values.ENVIRONMENT
exclude_fields:
  - template.nic
```

ID and name are always retained. Allowlist/exclusion paths traverse dictionary
keys; select a list container as a whole instead of selecting list indices.
Empty `include_fields` means all remaining sanitized fields. Exclusions are
additional removals after allowlisting. Neither option can exclude ID/name.
Filters run before allowlisting; grouping and composition run after it, so their
referenced fields must remain exported. An empty filtered result is valid.

## Filters and address selection

Filters are exact, case-sensitive, client-side comparisons against sanitized raw
record fields. Keys are ANDed; a list of values for one key is ORed. Missing
fields never match, including a filter for null. Numeric IDs also match their
string representation. These options do not reduce the server's list response.

```yaml
vm_filters:
  state: [active, off]
  user_id: 12
  template.values.ENVIRONMENT: production
host_filters:
  cluster_id: 3
```

`address_fields` is an ordered list of raw-record dotted paths. Paths may include
list indices for address lookup; containers are searched for recognized IP
fields. The default includes common top-level addresses and `template.nic`.
The first nonempty recognized address becomes `ansible_host`. If none exists,
the plugin leaves `ansible_host` unset; inventory discovery is not proof of SSH
reachability.

```yaml
address_fields:
  - template.nic.1.ip
  - template.nic.0.ip
  - private_ip
```

A composed `ansible_host` overrides this selection. Guests still need their own
SSH account and key; the HyperCloud API credentials do not log into a guest.

## Standard Ansible composition and grouping

The plugin uses Ansible's `Constructable` interface. Expressions are bare Jinja
expressions, without `{{ }}` wrappers:

```yaml
compose:
  ansible_user: "'clouduser'"
  ansible_host: hypercloud_vm.template.nic[0].ip
  display_name: hypercloud_vm.name
groups:
  production: hypercloud_vm.template['values'].ENVIRONMENT == 'production'
keyed_groups:
  - key: hypercloud_vm.state
    prefix: state
  - key: hypercloud_vm.group_id
    prefix: tenant
strict: false
```

Composition runs first, followed by expression groups and keyed groups. Default
built-in groups are also retained. `strict: true` fails on missing variables or
invalid expressions; false skips those expressions. Use VM-only inventory when
expressions reference VM-only variables, or guard expressions for host records.
The source file and expressions are trusted configuration; API values are data.
See Ansible's [inventory development documentation](https://docs.ansible.com/projects/ansible/latest/dev_guide/developing_inventory.html)
for the underlying constructed and cache interfaces.

## Caching and refresh

Caching is disabled by default. To enable persistent caching:

```yaml
cache: true
cache_plugin: ansible.builtin.jsonfile
cache_connection: .inventory_cache
cache_timeout: 300
cache_prefix: hypercloud_
```

The cache contains only filtered, projected, sanitized records, before custom
composition. It never stores API login responses or plaintext connection
credentials. Keys isolate the source path, normalized endpoint, username or
token fingerprint, TLS preference, enabled record types, filters, export policy,
and cache schema. A token rotation changes the key; rotating a password for the
same username does not change that principal's cache key.

A cache hit avoids API calls, including login, until expiry. Changes to external
permissions cannot be discovered from cached data; refresh after role or
permission changes. An API failure after cache expiry or forced refresh is
reported; stale data is not used as a fallback. Local cache files still contain
deployment metadata and should be accessible only to the controller account.
`.inventory_cache/` is ignored by Git and excluded from builds. For a custom
cache location, keep it outside the checkout or add it to both `.gitignore` and
`galaxy.yml` build exclusions.

```sh
ansible-inventory -i inventory_examples/local.hypercloud.yml --flush-cache --list
```

Ansible's `meta: refresh_inventory` also refreshes the plugin. When Ansible passes
`cache=False`, the plugin fetches fresh records and updates an enabled cache.
Changing constructed expressions or naming/address options reuses cached raw
records and reprocesses them; changing filters/field projection causes a new
fetch. Cache expiry is handled by the selected Ansible cache backend.

## List completeness and limits

The pinned Manifold v2 source's list methods have no pagination parameters. The
plugin uses its full-list VM and host endpoints; it does not invent page/cursor
parameters. Explicit `null` collections normalize to empty lists. Missing
collection keys, invalid envelopes, duplicate IDs, and signaled additional pages
fail instead of producing a silently incomplete inventory. The same list-envelope
checks apply to module discovery. A response with no pagination metadata cannot
prove that a server has not truncated it; verify counts on your deployment.

Run `ansible-doc -t inventory hypercloud.ansible.hypercloud` for all options.
Offline acceptance covers constructed groups/variables, redaction before cache,
cache hits/expiry/refresh, minimized exports, stable IDs after rename/reorder,
and null lists. Live validation of large deployments and product-version
compatibility remains pending.
