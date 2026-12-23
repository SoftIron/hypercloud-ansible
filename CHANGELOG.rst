================================
Hypercloud.Ansible Release Notes
================================

.. contents:: Topics

This changelog describes changes after version 0.4.0.

v0.6.0
======

Release Summary
---------------

Day-2 operations, local image upload, virtual routers, and tenant administration. Image upload, image type and enablement, router network interfaces without running instances, platform discovery, group administrators, primary groups, network locks, address ranges, held addresses, VM deployment, VM locks, VM group creation, locks, permissions, and ownership, saved VM disks, held router instances, and deletion of a VM that failed to boot were confirmed on a live deployment with core version 6.4.0.1. The new vm_recover, image_snapshot, and default_quota modules are verified against offline API fixtures only.

Minor Changes
-------------

- Add ``cluster_info``, ``datacenter_info``, ``zone_info``, and ``system_info`` modules.
- Add ``group_admin`` and ``default_quota`` modules.
- Add ``image_upload`` module to upload a local file with resumable transfers and register it as an image.
- Add ``lock`` module for VMs, templates, images, networks, routers, VM groups, and marketplace applications.
- Add ``network_address_range`` and ``network_lease`` modules.
- Add ``router_instantiate`` and ``router_nic`` modules to start virtual router instances and manage router network interfaces.
- Add ``vm_deploy``, ``vm_recover``, ``vm_disk_image``, and ``image_snapshot`` modules.
- VM modules - report the platform's reason when a VM reaches a failure state.
- image - add ``enabled`` and ``image_type`` options.
- ownership, permissions - support VM groups with ``resource_type=vm_group``.
- user_group - add ``primary`` option to change the primary group of a user.
- vm - delete a VM in a failure state with ``state=absent`` and ``force=true``.
- vm_power - ``state=running`` now releases a held VM instead of failing.
- vm_power - add ``suspended`` and ``undeployed`` states.

Bugfixes
--------

- Modules with ``attributes``, ``args``, ``metadata``, or ``context`` options - short values such as ``10`` no longer cause resource IDs and other results that contain them to be masked.
- marketplace_app, ownership, permissions - use the published ``/market/app/{id}`` routes to update, rename, delete, and administer existing applications.
- quota - when a user or group has no VM limits yet, setting one no longer sends every other limit as zero.
- security_group, ownership, permissions - use the published ``rename``, ``chown``, and ``chmod`` routes for security groups.
- user - no longer send an authentication driver that was not requested when creating a user.
- user - no longer warn that ``update_password`` lacks ``no_log``.
- user - require ``group_ids`` when creating a user, because the API rejects an omitted or empty list with an HTTP 500 error.
- vm_group - creating a group no longer reports a failure, and finding it by name works, when the API returns the record with other field names.

New Modules
-----------

- hypercloud.ansible.cluster_info - Discover HyperCloud clusters.
- hypercloud.ansible.datacenter_info - Discover HyperCloud datacenters.
- hypercloud.ansible.default_quota - Manage HyperCloud default quotas.
- hypercloud.ansible.group_admin - Manage HyperCloud group administrators.
- hypercloud.ansible.image_snapshot - Delete, restore, or flatten HyperCloud image snapshots.
- hypercloud.ansible.image_upload - Upload a local file as a HyperCloud image.
- hypercloud.ansible.lock - Lock or unlock HyperCloud resources.
- hypercloud.ansible.network_address_range - Manage HyperCloud network address ranges.
- hypercloud.ansible.network_lease - Hold or release HyperCloud network addresses.
- hypercloud.ansible.router_instantiate - Create the VMs of a HyperCloud virtual router.
- hypercloud.ansible.router_nic - Manage the network interfaces of a HyperCloud virtual router.
- hypercloud.ansible.system_info - Read the HyperCloud core version.
- hypercloud.ansible.vm_deploy - Deploy a HyperCloud VM on a chosen host.
- hypercloud.ansible.vm_disk_image - Save a HyperCloud VM disk as an image.
- hypercloud.ansible.vm_recover - Recover a HyperCloud VM from a stuck or failed operation.
- hypercloud.ansible.zone_info - Discover HyperCloud zones.

v0.5.2
======

Minor Changes
-------------

- vm - add ``reconcile_children`` to attach missing NICs and disks, add missing NIC security groups, and grow disks on existing VMs. The reconciliation is additive and never detaches or shrinks anything.
- vm_nic - add additive ``security_groups`` to attach security groups to a NIC, including at attachment time.

Bugfixes
--------

- Manifold HTTP errors now include the (redacted, truncated) API error body.
- vm - creation and reconcile no longer wait forever when the platform resolves ``$NAME``-style context expressions or drops template-level context keys such as ``NETWORK``; other context drift is still detected.
- vm_group - handle the instance-group endpoint returning a bare PascalCase record, and recover by ID when the name is already taken but the list endpoint is empty.

v0.5.1
======

Minor Changes
-------------

- Add ``vm_group`` and ``vm_group_info`` modules for VM (placement/affinity) groups.
- vm - add creation-time ``nics`` (network, security groups, IP, MAC, model) and ``disks`` (image, size, target, persistent) options; supplied lists replace the template's NICs/DISKs and are verified on later runs.
- vm - add creation-time ``vm_group`` option to place a new VM in an existing VM group.

v0.5.0
======

Release Summary
---------------

Inventory hardening and release preparation. Live HyperCloud provisioning and Phase 4 validation remain pending; source-contract and offline test coverage do not establish product-version compatibility.

Minor Changes
-------------

- Add inventory compose, groups, keyed_groups, ordered address_fields, exact client-side VM/host filters, include_fields, and exclude_fields.
- Add opt-in Ansible inventory caching with endpoint, principal, source, and export-policy isolation; only filtered and sanitized records are cached.
- Add tagged release validation, generated changelog/release notes, archive metadata, checksums, CI artifact downloads, and draft GitHub releases.

Breaking Changes / Porting Guide
--------------------------------

- Collection runtime metadata now limits ansible-core to the validated 2.21 series.
- Inventory names now default to endpoint-scoped stable IDs. Set hostname_format=name to retain display-name inventory; duplicate-name suffixes are deterministic.
- Inventory records and scalar host variables no longer export known credential fields, context, startup scripts, or raw template_text. Custom attributes require an explicit allowlist for stronger data minimization.

Security Fixes
--------------

- Remove known nested credential fields and opaque guest context before inventory export or persistence; retain no plaintext API credentials in cache keys or records.

Bugfixes
--------

- Fail when list response metadata signals additional pages rather than silently returning incomplete inventory or discovery.
- Normalize explicitly null list envelopes to empty lists in VM discovery and inventory while continuing to reject missing or malformed envelopes.

Known Issues
------------

- Automatic pagination is unavailable until a target server contract is verified. List methods in the pinned v2 source have no pagination arguments.
- Cached read permissions can become stale until expiry or refresh. Refresh after privilege changes; password rotation does not change a username-based cache principal.
- GitHub release jobs and the Python 3.13 matrix require execution in the destination repository. Local validation uses Python 3.12 and makes no live HyperCloud calls.
