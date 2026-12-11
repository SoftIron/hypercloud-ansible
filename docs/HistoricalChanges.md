# Historical implementation notes

Versions 0.1.0–0.4.0 were implemented before the tagged release process.
Their publication dates were not recorded. These notes preserve that history
without assigning release dates. The generated changelog starts after 0.4.0.

## 0.1.0

Collection foundation and legacy entry-point compatibility; historical implementation notes, publication date unrecorded.

## 0.2.0

- Add bounded state polling, transition handling, final observations, and mutation context on failures.
- Add vm_info for read-only VM discovery and vm_power for desired power states.
- Preserve the existing hypercloud_vm module and its submission-only interface.
- Verify named state enums against pinned public Manifold v2 bindings and add opt-in live power tests.

## 0.3.0

- Add an offline provisioning lifecycle harness and an opt-in live create/update/delete acceptance test.
- Add creation-time contextualization, SSH-key and startup-script overrides, redacted diffs, and disruption-controlled resizing.
- Add template_info, network_info, image_info, and datastore_info discovery modules with v2 response envelopes.
- Add vm provisioning with template inheritance, scoped identity lookup, sizing and user-template updates, and explicit termination disk policy.

## 0.4.0

- Add focused VM disk, NIC, snapshot, disk snapshot, schedule, and migration modules.
- Add installed-module HTTPS lifecycle acceptance tests and an opt-in disposable-group live test.
- Add seven discovery modules, bounded configuration polling, check mode, partial-progress reporting, and explicit uncertain mutation handling.
- Add template, image, network, security group, router, marketplace, and marketplace application lifecycle modules.
- Add user/group lifecycle, secondary membership, ownership, permissions, quotas, encoded ACL, and host status modules.

