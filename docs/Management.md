# Infrastructure and tenant management (0.4.0)

For an end-to-end first run, start with [Getting started](GettingStarted.md).
See the [documentation index](README.md) for all guides and modules.

Phase 4 adds 21 management modules and seven discovery modules. They use the
Manifold v2 source contract pinned in [API compatibility](api_compatibility.md).
The new modules have offline acceptance coverage; live compatibility with your
HyperCloud release remains to be recorded. Existing VM provisioning and power
interfaces remain available.

## Coverage

All names below have the prefix `hypercloud.ansible.`. Use `ansible-doc` for the
complete arguments and return contract, for example:

```sh
ansible-doc hypercloud.ansible.vm_disk
ansible-doc hypercloud.ansible.template
```

| Modules | Supported behavior | Important limits |
| --- | --- | --- |
| `vm_disk` | Attach an image or sized disk; detach; grow size in MiB | Select by exact target or existing `item_id`; no shrinking, guest filesystem resize, or implicit replacement |
| `vm_nic` | Attach to a network; detach; attach security groups | `security_groups` only adds, because the published detach route does not identify which group it removes. Explicit stable MAC for allocation, or existing `item_id`; network/MAC changes require explicit detach/attach |
| `template` | Create, merge attributes, rename, clone, delete | `disk_copy` is an explicit clone option, default false |
| `image` | Create/import, merge attributes, rename, clone, delete, persistence, type, enable/disable | Import uses a server-accessible `PATH` and `datastore_id`; use `image_upload` for local files |
| `image_upload` | Upload a local file and register it as an image; resumes interrupted transfers | Skips the upload when the image name already exists; file contents are not compared |
| `image_snapshot` | Delete, request restoration, or flatten an image snapshot | Restore and flatten require `wait: false` and always report changed |
| `vm_disk_image` | Save a VM disk, or one of its snapshots, as a new image | An existing image with the same name is left unchanged; does not prove the image is ready to use |
| `vm_deploy` | Deploy a pending, held, stopped, or undeployed VM on a chosen host | Refuses a VM running on another host; use `vm_migrate` |
| `vm_recover` | Retry a failed operation, or declare its outcome | An operation that is still in progress requires `force: true`; to delete a failed VM use `vm` with `state: absent` and `force: true`; recreate is not offered |
| `lock` | Lock/unlock VMs, templates, images, networks, routers, VM groups, applications | The API does not report the lock level, so unlock first to change it. A `manage` lock reads as `locked: false` on core 6.4.0.1, so a lock time also counts as locked |
| `network_address_range` | Add, resize, remove ranges; free ranges reserved from a parent network | Select by first IP/MAC or `ar_id`; type and start address changes are refused |
| `network_lease` | Hold or release one IP or MAC address | Refuses addresses in use |
| `vm_group` | Create, merge attributes and ROLE vectors, rename, delete VM (placement/affinity) groups via `/v2/cloud/instance-group` | Use `vm_group` on the `vm` module to place a new VM in a group; role matching is positional and offline-tested only |
| `network`, `security_group`, `router` | Create, merge attributes, rename, delete | Security groups also clone and optionally commit updated rules; see `router_instantiate` and `router_nic` for router VMs and interfaces |
| `router_instantiate` | Create a router's VMs from a virtual router template | Runs once; changing the number of existing instances is refused. Waiting confirms the VMs are listed, not running |
| `router_nic` | Add or remove a router NIC | Selected by network, optional IP, or `nic_id`; replacement is refused. NICs are read from the router's `template_text` |
| `marketplace`, `marketplace_app` | Create, merge attributes, rename, delete | Application allocation requires `market_id`; existing parent is read and validated |
| `vm_migrate` | Move a running VM to an existing host | Live by default; offline requires `allow_shutdown: true`; placement verified from latest history record |
| `host` | Set enabled, disabled, offline status | Does not evacuate guests; numeric states require a deployment-verified `expected_state` |
| `user`, `group` | Create, merge template attributes, delete | Creating a user requires `target_password` and at least one group in `group_ids`; user enable/disable and explicit password rotation; no verified rename endpoint |
| `user_group` | Add/remove secondary membership; change the primary group with `primary: true` | Refuses primary group removal; whether the user stays in the previous primary group is up to the platform |
| `group_admin` | Grant or revoke group administration | One user per task |
| `ownership`, `permissions` | Reconcile supplied owner/group or permission bits | VM/template/image/network/security group/router/marketplace/application/VM group resources |
| `quota` | Reconcile user/group instance, datastore, network, image limits | Preserves omitted limits, except when every VM limit reads as zero, which means none are set; usage counters rejected |
| `default_quota` | Set limits for users or groups without their own quota | Existing zero limits are not written back, because the API does not distinguish them from unset limits |
| `acl` | Create/delete an exact encoded ACL tuple | Inputs are API-encoded fields, not plain user/resource IDs |
| `vm_snapshot`, `vm_disk_snapshot` | Create, delete, request restoration | Restore requires `wait: false` and always reports changed |
| `vm_schedule` | Create, update, delete a scheduled action | Absolute Unix timestamps; select by action/time or existing `item_id` |

New discovery modules are `vm_group_info`, `security_group_info`, `router_info`, `marketplace_info`,
`marketplace_app_info`, `user_info`, `group_info`, and `host_info`. They support
`resource_id`, exact `name`, and optional `user_id`/`group_id` owner filters.
`user_info` recursively strips known password, login-token, RadosGW credential,
and raw `template_text` fields. Custom attributes may still contain sensitive
data; treat discovery results as deployment data. Existing
`template_info`, `network_info`, `image_info`, and `datastore_info` keep their
resource-specific ID arguments from 0.3.0.

`cluster_info`, `datacenter_info`, and `zone_info` support `resource_id` and exact
`name`; these records have no owner. `system_info` returns the core version only,
because the system configuration contains credentials.

`host_info` returns API `host_share` capacity/usage fields in their native units.
No host state mapping or capacity-unit conversion is inferred. Inspect your
release's response before automating host status or capacity decisions.

## Shared behavior

Connection options and environment credentials are the same as `vm` and
`vm_power`. TLS validation defaults to true. Existing examples accept your
`hypercloud_validate_certs` variable; direct module calls use `validate_certs`.
A play's `module_defaults` can set it for every invocation of a named module.

Resource lifecycle modules select by explicit `resource_id` or exact `name`.
Duplicate scoped names fail. Supplying an ID that is missing never creates a
replacement. `user_id` and `group_id` select existing resources; creation uses
the authenticated owner. Use `ownership` for subsequent owner changes. There is
no cross-controller locking or atomic create-if-absent guarantee.

Only supplied fields are managed. `attributes` accepts template scalars,
dictionaries, and nonempty lists of vector dictionaries, with case-insensitive
attribute keys. Duplicate keys and invalid names are rejected, strings are
escaped, and hidden from the reported task arguments. Values of four or more
characters (eight for numbers) are also masked wherever they appear in results. `NAME` belongs in `name`.
Updates use the API's merge option; omitted keys are preserved. Vector merge
semantics depend on the server, and supplied vectors must round-trip as the
requested ordered list for waiting to succeed. Empty lists do not clear fields.
Prefer explicit lifecycle modules for disks, NICs, snapshots, quotas, and rules
propagation. An attribute the API does not expose cannot be confirmed: a bounded
wait fails rather than claiming convergence. In particular, image type fields
may use numeric response values that do not match symbolic template values.

All new management modules support check mode: reads and validation occur, but
resource writes and polling do not. Creation returns no allocated ID in check
mode. The default wait is 300 seconds with a 2-second polling interval. One
budget covers reads, authentication, writes, and polling. `wait: false` submits
without claiming completion. Creation with waiting disabled stops after
allocation; rerun once visible to apply any remaining user/group metadata or
resource-specific flags. `completed: true` means the requested observable
configuration or absence was confirmed; it does not mean a guest is ready or an
image import has reached an unverified numeric READY state.

Results include `resource_id`, ordered `actions`, `submitted`,
`mutation_attempted`, `outcome_unknown`, and `completed`; VM operations also
include `vm_id` and the last observed named states. Failures retain accepted
partial progress. A lost mutation response is never automatically replayed.
Inspect the current resource before rerunning after an unknown outcome.
Operations with multiple writes are not atomic; no automatic rollback is made.

Deletion explicitly deletes only the selected object. Platform dependency
checks and cascading/storage effects still apply. VM disk detach does not
explicitly delete its backing image, and image deletion can destroy stored data.
Snapshot restoration can discard later guest changes. Use an isolated test
resource when verifying your release's storage behavior.

## Examples

Attach an image-backed disk and repeat the same task to verify idempotency:

```yaml
- name: Attach the data image
  hypercloud.ansible.vm_disk:
    vm_id: "{{ hypercloud_vm_id }}"
    target: vdb
    image_id: "{{ hypercloud_image_id }}"
    size: 10240
  register: disk

- name: Grow the same disk to 20 GiB
  hypercloud.ansible.vm_disk:
    vm_id: "{{ hypercloud_vm_id }}"
    item_id: "{{ disk.resource_id }}"
    size: 20480

- name: Attach a NIC with a stable MAC
  hypercloud.ansible.vm_nic:
    vm_id: "{{ hypercloud_vm_id }}"
    mac: "{{ hypercloud_test_mac }}"
    network_id: "{{ hypercloud_network_id }}"
```

The stable disk target/MAC avoids allocating another attachment on a second run.
Persistence is a creation-time disk property; to change an image's persistence,
use `image` with `resource_id` and `persistent`. Existing attachment identity or
persistence changes fail instead of replacing it.

Clone a template and set managed metadata without creating a VM:

```yaml
- name: Maintain a template clone
  hypercloud.ansible.template:
    name: automation-base
    source_id: "{{ hypercloud_template_id }}"
    disk_copy: false
    attributes:
      DESCRIPTION: Managed by Ansible
```

For existing objects, `source_id`, image clone datastore, network `cluster_id`,
user `group_ids`, and `disk_copy` do not migrate or recreate resources.
User `auth_driver` differences are rejected. `target_password` defaults to
creation-only behavior because passwords are write-only. Set
`update_password: always` to rotate explicitly on every invocation; the result
reports accepted submission with `completed: false`.

Manage only supplied permission and quota limits:

```yaml
- name: Allow group use of a template
  hypercloud.ansible.permissions:
    resource_type: template
    resource_id: "{{ hypercloud_template_id }}"
    permissions:
      group_use: true

- name: Limit a group's VM allocation
  hypercloud.ansible.quota:
    resource_type: group
    resource_id: "{{ hypercloud_group_id }}"
    instance_quota:
      instances: 10
      cpu: 20
      memory: 20480
```

Quota keys are lowercase API fields: `cpu`, `memory`, `instances`,
`running_cpu`, `running_memory`, `running_instances`, `system_disk_size`.
Datastore records use `id`, `size`, `images`; network records use `id`, `leases`;
image records use `id`, `running_instances`. Limits permit the platform's -1/-2
sentinels. Default quota policies and usage counters are not managed. Exact
roles and limit/sentinel semantics must be checked on the target release.

`security_group` with `commit: true` commits after a template update, waits for
outdated/updating instance queues to clear, and fails on error instances. It
cannot prove packet delivery. ACL fields use the pinned API's encoded principal,
resource, rights, and optional zone integers; no plain-ID encoding is guessed.

VM and disk snapshot restoration must explicitly request `state: restored` and
`wait: false`. Seeing an active snapshot marker cannot prove that a new restore
finished. A schedule uses an absolute `time` and an `action`; updating by
`item_id` preserves omitted scheduling fields. It does not wait for the future
action to execute.

## Uploading images

`image_upload` sends a file from the host running the module, so use
`connection: local` for files on the controller:

```yaml
- name: Upload a disk image
  hypercloud.ansible.image_upload:
    src: /srv/images/debian-13.qcow2
    name: debian-13
    datastore_id: 1
  register: upload
```

The file goes to the `v3-preview/upload` resumable service in `chunk_size` MiB
requests. It is then registered through `POST /v2/cloud/image` with `PATH` set to
the staged file under the datastore's `staging_dir`. The transfer resumes by
itself after dropped connections and server errors. If it still fails, the
result includes `upload_id`; rerun the task with that value and the same file to
continue. The same applies when the transfer succeeds but registration fails.

Prefer username/password authentication for large files. The access token lasts
about ten minutes, and a supplied `token` cannot be renewed. `timeout` bounds
each request; raise it or lower `chunk_size` on slow links.

Waiting ends when the import finishes, and fails if the image reports an error.
The module does not remove staged files, and server cleanup after failed or abandoned uploads is unverified.

## Image states

The API reports numeric image states. The `image` and `image_upload` modules use
the [OpenNebula numbering](https://docs.opennebula.io/7.0/product/operation_references/configuration_references/img_states):
`0` init, `1` ready, `2` used, `3` disabled, `4` locked, `5` error, `6` clone,
`7` delete, and `8` to `10` for persistent and locked images in use. Types are `0`
OS, `1` CDROM, and `2` DATABLOCK. States `1` and `3` and all three types were
confirmed on a live deployment (core 6.4.0.1); the other states were not.

`enabled: false` is accepted only for a ready image. Images in use, being cloned,
or in the error state are refused.

## Test and rollout

The simplest offline check builds and installs a temporary collection, then runs
unit tests, documentation, syntax checks, and local HTTPS Ansible runtime tests:

```sh
. .venv/bin/activate
python scripts/check.py
# Full Ansible packaging and module checks:
python scripts/check.py --sanity
```

These checks contact only local fixture servers. To test the live Phase 4 shared
resource lifecycle, build and install this checkout and explicitly select a fresh test group:

```sh
ansible-galaxy collection build --output-path /tmp --force
ansible-galaxy collection install /tmp/hypercloud-ansible-0.6.0.tar.gz --force
ansible-playbook -i localhost, tests/integration/management.yml \
  -e hypercloud_phase4_test=true \
  -e hypercloud_test_group_name=ansible-test-phase4
```

Credentials come from the usual environment variables. If needed, append
`-e @examples/group_vars/all.yml` to reuse your local certificate preference.
That local file is excluded from collection artifacts.

The live test refuses an existing group, predicts creation, creates a group,
verifies repeat idempotency, updates metadata, verifies repeat idempotency,
checks deletion prediction, deletes, and verifies repeated deletion. Cleanup
runs only for the newly returned ID whose name was independently verified.
Read the playbook before running it; the account needs group create/read/update/
delete access. It does not test disks, migration, ACLs, or host state changes.

`tests/integration/platform.yml` covers platform discovery, image enable/disable
and type changes, and router NICs. It creates and deletes its own 10 MiB image and
a router without VMs, and needs an image datastore and a network with a free address:

```sh
ansible-playbook -i localhost, tests/integration/platform.yml \
  -e hypercloud_platform_test=true -e hypercloud_test_name=ansible-test-platform \
  -e hypercloud_datastore_id=1 -e hypercloud_network_id=1
```

`tests/integration/tenancy.yml` covers group administrators, primary groups, a user
quota, address ranges, held addresses, and locks. It creates and deletes its own
user, group, and a network definition that no VM uses:

```sh
ansible-playbook -i localhost, tests/integration/tenancy.yml \
  -e hypercloud_tenancy_test=true -e hypercloud_test_name=ansible-test-tenancy \
  -e hypercloud_vlan_id=77 -e hypercloud_reference_network_id=14
```

The last two are optional. Use an unused VLAN, and an existing network whose driver
and physical device the test should copy. In your own playbooks, set the VLAN with
`attributes` on the `network` module: `VLAN_ID`, with `VN_MAD` and `PHYDEV` as your
other networks use them.

`tests/integration/compute.yml` covers `vm_deploy`, security groups on `vm_nic`,
`vm_disk_image`, VM locks, `router_instantiate`, and locks, permissions, and ownership
of VM groups. It creates and deletes its own templates, 10 MiB blank disk, security group,
VM group, router, and three VMs. One VM with
128 MiB of memory runs briefly without an operating system; the two router VMs stay
on hold and never start. It needs an image datastore and a network with three free addresses:

```sh
ansible-playbook -i localhost, tests/integration/compute.yml \
  -e hypercloud_compute_test=true -e hypercloud_test_name=ansible-test-compute \
  -e hypercloud_datastore_id=1 -e hypercloud_network_id=1
```

Choose a network that running VMs already use on the chosen host. A VM fails to boot when
the host lacks the network's bridge.

Add `-e hypercloud_host_id=2` to choose the host; otherwise the first monitored host is
used. If cleanup fails, the last step names anything that must be deleted by hand.

Then test the specific feature you need on disposable resources: inspect its
`*_info` output, run check mode, apply once, rerun unchanged, and inspect storage
or placement effects independently. Record product version, account role, auth
method, commands, and output in [API compatibility](api_compatibility.md).
No live Phase 3 provisioning or Phase 4 result is claimed by the offline suite.

## Further API coverage

This release covers the Phase 4 resource families, with explicit limits above.
Network reservations (the published route uses POST, the Go bindings PATCH),
network templates, cluster/datacenter/zone CRUD, and automated host evacuation are further work. Generic template merges
are not substitutes for those dedicated APIs. Inventory composition and caching
remain the next separate roadmap phase.
