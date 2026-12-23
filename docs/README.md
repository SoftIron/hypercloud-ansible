# HyperCloud Ansible documentation

Start with [Getting started](GettingStarted.md) for a complete installation,
configuration, read-only discovery, inventory, power, provisioning, and cleanup
walkthrough. All examples use the `hypercloud.ansible` collection namespace.

## Reading order

| Guide | Use it for |
| --- | --- |
| [Getting started](GettingStarted.md) | First installation through your first managed VM |
| [Example catalog](../examples/README.md) | Choose a runnable playbook and its required variables |
| [Inventory](Inventory.md) | Groups, host variables, address selection, legacy migration |
| [Module usage](Ansible.md) | Authentication, power behavior, waiting, legacy entry points |
| [Provisioning](Provisioning.md) | Templates, sizing, metadata, context, disk policies |
| [Management](Management.md) | Attachments, infrastructure, snapshots, migration, tenant administration |
| [Resource coverage](resource_coverage.md) | Supported endpoints, permission requirements, live-validation status |
| [API compatibility](api_compatibility.md) | Runtime versions, pinned API source, verified and unverified behavior |
| [Architecture](architecture.md) | Shared client, reconciliation, polling, and failure handling |
| [Releasing](Releasing.md) | Version policy, generated notes, tagged builds, draft publication |
| [Support](../SUPPORT.md) | Issue reporting and runtime/API support scope |
| [Historical changes](HistoricalChanges.md) | Undated implementation history before the release workflow |

## Module index

Every module below ships with argument help, examples, and return documentation.
Use its fully qualified name with `ansible-doc`, for example
`ansible-doc hypercloud.ansible.vm_disk`. To see the installed catalog, run
`ansible-doc -l hypercloud.ansible`.

| Module(s), after `hypercloud.ansible.` | Purpose | Guide |
| --- | --- | --- |
| `vm_info` | List/read VMs; exact name filtering | [Getting started](GettingStarted.md#5-run-your-first-read-only-commands) |
| `vm_power` | Desired VM power states and bounded waiting | [Module usage](Ansible.md) |
| `vm` | Template-based creation, selected configuration, termination | [Provisioning](Provisioning.md) |
| `hypercloud_vm` | Legacy combined read/power interface | [Migration and usage](Ansible.md) |
| `template_info`, `network_info`, `image_info`, `datastore_info` | Provisioning resource discovery; resource-specific ID arguments | [Provisioning](Provisioning.md) |
| `security_group_info`, `router_info`, `host_info` | Infrastructure discovery and raw host capacity | [Management](Management.md) |
| `marketplace_info`, `marketplace_app_info` | Marketplace/application discovery | [Management](Management.md) |
| `cluster_info`, `datacenter_info`, `zone_info`, `system_info` | Platform topology and core version | [Management](Management.md) |
| `user_info`, `group_info` | Tenant discovery; known user credential fields removed | [Management](Management.md) |
| `vm_disk` | Attach/detach and grow disks | [Management](Management.md#examples) |
| `vm_nic` | Attach/detach NICs with stable MAC/network selection; attach security groups | [Management](Management.md#examples) |
| `vm_snapshot`, `vm_disk_snapshot` | Snapshot lifecycle and submission-only restore | [Management](Management.md) |
| `vm_schedule` | Absolute-time scheduled VM actions | [Management](Management.md) |
| `vm_deploy`, `vm_recover` | Deploy on a chosen host; recover stuck or failed operations | [Management](Management.md) |
| `vm_disk_image` | Save a disk as an image | [Management](Management.md) |
| `network_address_range`, `network_lease` | Address ranges and held addresses | [Management](Management.md) |
| `image_snapshot` | Delete, restore, or flatten image snapshots | [Management](Management.md) |
| `lock` | Lock and unlock resources | [Management](Management.md) |
| `vm_migrate` | Move a running VM to an existing host | [Management](Management.md) |
| `image_upload` | Upload a local file as an image | [Management](Management.md#uploading-images) |
| `template`, `image` | Resource lifecycle and cloning; server-side image import | [Management](Management.md) |
| `network`, `security_group`, `router` | Network resource lifecycle; optional security-group commit | [Management](Management.md) |
| `router_instantiate`, `router_nic` | Router VMs and network interfaces | [Management](Management.md) |
| `host` | Enabled/disabled/offline status; explicit numeric state mapping | [Management](Management.md) |
| `marketplace`, `marketplace_app` | Marketplace/application lifecycle | [Management](Management.md) |
| `user`, `group`, `user_group` | Tenant lifecycle, secondary memberships, primary group | [Management](Management.md) |
| `group_admin`, `default_quota` | Group administrators; default user and group limits | [Management](Management.md) |
| `ownership`, `permissions`, `quota`, `acl` | Selected ownership, permission bits, quotas, encoded ACL tuples | [Management](Management.md) |

The inventory plugin has its own help:

```sh
ansible-doc -t inventory hypercloud.ansible.hypercloud
```

The examples in `ansible-doc` are task snippets for a playbook. Connection
credentials can come from `HYPERCLOUD_*` environment variables. For a complete
playbook with local connection and certificate settings, use the
[walkthrough](GettingStarted.md) and [runnable examples](../examples/README.md).

Some fields are creation-only, some actions cannot prove completion, and some
operations require administrator permissions. Use the resource guide and
installed argument help together. Offline fixture coverage does not establish
live compatibility for every HyperCloud release; the compatibility and coverage
pages record those limits explicitly.
