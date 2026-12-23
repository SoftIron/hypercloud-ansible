# Runnable examples

Follow [Getting started](../docs/GettingStarted.md) first for installation,
credentials, and certificate configuration. Run commands from the checkout
root, with the collection installed and the Python environment active.

Playbooks here use `connection: local` and the controller's Python. They manage
HyperCloud through HTTPS and do not require guest SSH. `inventory_report.yml`
uses dynamic inventory but also runs locally.

## Local configuration

If `examples/group_vars/all.yml` does not already exist, create it from
`settings.yml.example`:

```sh
mkdir -p examples/group_vars
cp examples/settings.yml.example examples/group_vars/all.yml
```

Keep credentials in the environment. Edit `hypercloud_validate_certs` in the
local file if required for your lab. Existing local settings should be kept.
The file is ignored by Git and excluded from collection archives. Inventory
reads its own `validate_certs` option, separately from playbook variables.

## Choose a playbook

| Playbook | Effect | Inputs |
| --- | --- | --- |
| [quickstart.yml](quickstart.yml) | Read-only VM summary; recommended first command | Optional `hypercloud_vm_id` or exact `hypercloud_vm_name`, mutually exclusive |
| [inventory_report.yml](inventory_report.yml) | Read-only report of inventory VM identities/addresses | Dynamic inventory source; optional `--limit` |
| [discovery.yml](discovery.yml) | Read templates, networks, images, datastores | Read permissions for these resources |
| [management.yml](management.yml) | Read host capacity and security groups | Host/security-group read permissions |
| [power.yml](power.yml) | List VMs; with an ID, ensure that VM is running | Optional `hypercloud_vm_id`; use a disposable VM for the first change |
| [provision.yml](provision.yml) | Create/reconcile a template-based VM | `hypercloud_template_id`, `hypercloud_vm_name` |
| [upload_image.yml](upload_image.yml) | Upload a local file as an image | `hypercloud_image_src`, `hypercloud_image_name`, `hypercloud_datastore_id`; optional `hypercloud_image_type` |
| [delete_vm.yml](delete_vm.yml) | Terminate one explicitly selected VM | `hypercloud_vm_id`; optional `hypercloud_disk_policy`, default `preserve_persistent` |
| [vms.yml](vms.yml) | Legacy combined-module listing | Username/password environment credentials; prefer quickstart for token support |
| [syslog.yml](syslog.yml) | Site-specific legacy example | Read/edit its VM selection and credentials before using |

Read-only starting commands:

```sh
ansible-playbook -i localhost, examples/quickstart.yml
ansible-playbook -i localhost, examples/discovery.yml
ansible-inventory -i inventory_examples/local.hypercloud.yml --graph
ansible-playbook -i inventory_examples/local.hypercloud.yml examples/inventory_report.yml
```

Create the local inventory file as shown in the walkthrough before the last two
commands. It is copied from
[quickstart.hypercloud.yml](../inventory_examples/quickstart.hypercloud.yml).

For a change, inspect the selected resource, preview with `--check`, apply, then
repeat to verify `changed=0` for an already-satisfied desired state. VM IDs such
as `7` in the guides are examples, not selections made by the project. Check
mode reads the API and validates inputs; it does not allocate resources or
produce an ID for a predicted creation. Deletion and snapshot restore can
remove guest changes; use the documented disk/restore policies.

## More module examples

Every installed module includes examples in its `ansible-doc` page:

```sh
ansible-doc -l hypercloud.ansible
ansible-doc hypercloud.ansible.vm_disk
ansible-doc hypercloud.ansible.vm_schedule
ansible-doc hypercloud.ansible.user
```

Use the [module index](../docs/README.md#module-index) to find all 36 modules and
[Management.md](../docs/Management.md) for attachment, cloning, permission, quota,
and restore examples/limits. Module documentation examples are task snippets;
place them inside a play with connection settings as shown in the walkthrough.

Live acceptance playbooks are under `tests/integration/`, with separate explicit
resource selections and cleanup. `python scripts/check.py` validates the built
collection and local HTTPS fixtures; it does not run live acceptance or contact
your HyperCloud deployment.

An [advanced inventory sample](../inventory_examples/advanced.hypercloud.yml)
demonstrates filtered, minimized inventory with custom groups and caching.
Read the [inventory migration guide](../docs/Inventory.md) for the 0.5.0 stable
hostname default and the `hostname_format: name` compatibility option.
