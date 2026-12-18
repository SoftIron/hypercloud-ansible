================================
Hypercloud.Ansible Release Notes
================================

.. contents:: Topics

This changelog describes changes after version 0.4.0.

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
