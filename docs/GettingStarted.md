# Getting started with HyperCloud Ansible

This walkthrough takes you from a checkout to a working VM list, dynamic
inventory, and your first managed VM. Start with the read-only steps, then use a
disposable VM for the change examples. Commands use Bash on a Linux/macOS Ansible
controller or a Linux environment such as WSL. Run them from the repository root.
Steps 1–6 give you a read-only first session. Steps 7–9 change an explicitly
selected disposable VM; steps 10–11 cover reference material and testing.
If you already installed this project, verify your environment and continue at
[configuration](#3-configure-the-api-connection).

## 1. Understand the pieces

`hypercloud.ansible` is an **Ansible collection**: it packages modules and an
inventory plugin. `hypercloud.ansible.vm_power` is one module inside it. A
playbook is a YAML file that calls modules; dynamic inventory asks HyperCloud
which machines exist and makes their data available to Ansible.

The API playbooks run on your controller using HTTPS. You do not need SSH access
or Python installed inside a guest to list, create, or power-manage its VM.
Configuring software inside a guest is a separate Ansible connection using its
address, guest account, and SSH credentials.

You need Python 3.12+, ansible-core 2.21, network access to the HyperCloud API,
and an account/token allowed to perform the operations you choose. VM read
permission is enough for the first VM-list example; infrastructure and tenant
operations can require broader access. Product-version compatibility and current
live-validation limits are recorded in [API compatibility](api_compatibility.md).

## 2. Install and verify the collection

Open your checkout and activate a suitable Python environment:

```sh
cd /path/to/hypercloud-ansible
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python --version
ansible --version
```

If `.venv` already uses Python 3.12+, simply activate it. If `python3.12` is not
available, install it through your operating system first. Upgrading pip does
not upgrade an environment's Python interpreter.

Build the archive on this machine and install it:

```sh
ansible-galaxy collection build --output-path /tmp --force
ansible-galaxy collection install /tmp/hypercloud-ansible-0.5.0.tar.gz --force --offline
ansible-galaxy collection list hypercloud.ansible
ansible-doc hypercloud.ansible.vm_info
ansible-doc -t inventory hypercloud.ansible.hypercloud
```

Expect version `0.5.0` in the collection listing and help for both plugins. Use
`q` to leave the documentation pager. The version comes from `galaxy.yml`; use
the corresponding archive name if you later change versions.

Use **`ansible-galaxy collection install`**, including the word `collection`.
An error about a role missing `meta/main.yml` usually means the role installer
was invoked. This collection uses `galaxy.yml`. The archive must exist on the
machine where you install it; a `/tmp` path from another controller is not
transferred automatically. See Ansible's official
[collection installation guide](https://docs.ansible.com/projects/ansible/latest/collections_guide/collections_installing.html)
for archive installation and alternate collection paths.

## 3. Configure the API connection

Choose **one** authentication method in the same terminal where you run Ansible.
The URL is the server base URL; omit `/manifold-api` and `/v2/cloud`.

For username/password authentication:

```sh
unset HYPERCLOUD_TOKEN
export HYPERCLOUD_URL='https://cloud.example.com'
export HYPERCLOUD_USERNAME='your-api-user'
read -rs -p 'HyperCloud password: ' HYPERCLOUD_PASSWORD
export HYPERCLOUD_PASSWORD
```

The password input is hidden. Press Enter, then run the export command. Use your
own endpoint and account. Environment variables apply to the current terminal
and its child processes; set them again in a new terminal/session.

Alternatively, for an existing token:

```sh
unset HYPERCLOUD_USERNAME HYPERCLOUD_PASSWORD
export HYPERCLOUD_URL='https://cloud.example.com'
read -rs -p 'HyperCloud token: ' HYPERCLOUD_TOKEN
export HYPERCLOUD_TOKEN
```

Do not set both authentication methods. Keep secrets out of committed playbooks
and command-line arguments. For stored credentials, Ansible Vault can protect
variables passed as the module's `username`/`password` or `token` options; the
inventory plugin in this release reads its own source options or the environment
and does not evaluate playbook `lookup` expressions.

## 4. Save certificate preferences once

TLS certificate validation defaults to true. With a trusted API certificate,
no override is needed. The runnable playbook examples also read
`hypercloud_validate_certs` from `examples/group_vars/all.yml`.

If you already have that local file, keep it. Otherwise create it once:

```sh
mkdir -p examples/group_vars
cp examples/settings.yml.example examples/group_vars/all.yml
```

For a trusted self-signed lab, edit that local file to contain:

```yaml
hypercloud_validate_certs: false
```

Leave it true when the certificate is trusted. This local file is ignored by
Git and excluded from collection archives. Ansible loads it automatically for
the playbooks under `examples/`, so you do not need to repeat the CLI override.

There are two separate configuration scopes:

| Usage | Where to set certificate validation |
| --- | --- |
| Supplied `examples/*.yml` playbooks | `hypercloud_validate_certs` in `examples/group_vars/all.yml` |
| Dynamic inventory | Literal `validate_certs` in your inventory source YAML |
| A module called directly or in your own playbook | Module option `validate_certs`, or that module's `module_defaults` |

`hypercloud_validate_certs` is a variable used by the supplied examples; it is
not a global Ansible configuration key or an environment option. The inventory
plugin does not read it. For a playbook outside `examples/`, put its variables
in that playbook directory's `group_vars/all.yml` or pass
`-e @examples/group_vars/all.yml` explicitly.

## 5. Run your first read-only commands

List VM IDs, names, and states:

```sh
ansible-playbook -i localhost, examples/quickstart.yml
```

The comma in `localhost,` makes this an inline inventory. The playbook uses
`connection: local` and the active environment's Python interpreter. Expect a
summary for every visible VM and `changed=0` in the recap. An empty result means
no matching VMs were visible to this account; it is not a provisioning request.

Read one VM using an ID from that output, or filter by exact name:

```sh
ansible-playbook -i localhost, examples/quickstart.yml -e hypercloud_vm_id=7
ansible-playbook -i localhost, examples/quickstart.yml -e hypercloud_vm_name=web01
```

Replace `7` and `web01` with real values. Choose either ID or name, not both.
Names are case-sensitive and can match multiple VMs; use IDs for later changes.

You can also call a module directly, without a playbook:

```sh
ansible localhost -i localhost, -c local -m hypercloud.ansible.vm_info \
  -e "ansible_python_interpreter=$VIRTUAL_ENV/bin/python"
```

This direct call uses certificate validation by default and returns raw VM data.
For a self-signed lab, append `-a 'validate_certs=false'`. Direct module calls do
not apply the examples' certificate wrapper automatically.

Discover the resources available for provisioning and management:

```sh
ansible-playbook -i localhost, examples/discovery.yml
ansible-playbook -i localhost, examples/management.yml
```

The first lists templates and counts networks, images, and datastores. The
second reads physical host capacity and security groups. A 403 can mean that
this account lacks access to a resource even though VM discovery succeeded.

## 6. Build and use dynamic inventory

Create a local inventory source once:

```sh
cp inventory_examples/quickstart.hypercloud.yml inventory_examples/local.hypercloud.yml
```

It starts with this configuration:

```yaml
plugin: hypercloud.ansible.hypercloud
validate_certs: true
include_vms: true
include_hosts: false
hostname_format: id
```

For a self-signed lab, change `validate_certs` in this local file to false.
Credentials come from the same environment as the modules. The local file is
ignored by Git and excluded from builds. Do not overwrite it on subsequent runs.
VM-only inventory avoids requiring physical host access. Set `include_hosts:
true` if you want physical hosts too and your account can read them.

Display the group structure, then inspect the JSON data:

```sh
ansible-inventory -i inventory_examples/local.hypercloud.yml --graph
ansible-inventory -i inventory_examples/local.hypercloud.yml --list
ansible-inventory -i inventory_examples/local.hypercloud.yml --host hc_ENDPOINT_vm_7
```

Replace `hc_ENDPOINT_vm_7` with the actual inventory name from the graph.
Names now use an endpoint digest, record type, and ID, so a VM rename does not
change its inventory identity. Set `hostname_format: name` for compatibility
with older name-based inventory. Expect `hypercloud_vms`
and state groups such as `hypercloud_vm_state_active`. Physical hosts, when
enabled, enter `hypercloud_hosts`. Group names depend on fields actually returned
by your API. In compatibility name mode, duplicate machine names receive deterministic
endpoint/type/ID suffixes.

Each VM has its sanitized record in `hypercloud_vm`, plus scalar variables such as
`hypercloud_vm_id`. `ansible_host` is set only when a recognized address is
returned. Discovery can succeed without a usable SSH address. Inventory still contains
deployment metadata and may include sensitive custom attributes; review it before sharing output.

Use that inventory in a playbook:

```sh
ansible-playbook -i inventory_examples/local.hypercloud.yml examples/inventory_report.yml
ansible-playbook -i inventory_examples/local.hypercloud.yml examples/inventory_report.yml --limit hc_ENDPOINT_vm_7
```

This example reports inventory identity, VM state, and the available address. It
runs locally and does not SSH to guests or change VM power. It demonstrates
`hosts: hypercloud_vms`, `inventory_hostname`, and `hypercloud_vm.id`. Use the inventory guide to add field allowlists,
`compose`/groups, filters, and caching. To manage
VMs from a guest-targeted play, delegate API tasks to localhost and pass the sanitized
record's ID; guest software tasks use a separate SSH connection. Details and
current grouping/address limits are in [Inventory.md](Inventory.md).

## 7. Preview a power change, apply it, and repeat

Choose an existing disposable VM from step 5. This example ensures VM `7` is
running; replace that ID with your selected VM's ID:

```sh
ansible-playbook -i localhost, examples/power.yml -e hypercloud_vm_id=7 --check
ansible-playbook -i localhost, examples/power.yml -e hypercloud_vm_id=7
ansible-playbook -i localhost, examples/power.yml -e hypercloud_vm_id=7
```

Check mode reads and predicts without submitting the power operation. A VM
already running reports no change. Otherwise the apply command submits once and
waits for the running state; repeating it should report `changed=0`. Running
this playbook without an ID only lists VMs.

`vm_power` manages power state; `vm` manages existence and configuration. A
successful power result does not prove guest networking or application readiness.
`wait: false` means submission only. Reboot is an always-changing action that
requires `wait: false`; see [module usage](Ansible.md).

## 8. Create a disposable VM from a template

This optional step creates real resources. Choose a template ID from
`examples/discovery.yml` whose image, disks, networks, and capacity are suitable
for your lab. In the commands below, replace template `42` with that ID:

```sh
ansible-playbook -i localhost, examples/provision.yml \
  -e hypercloud_template_id=42 -e hypercloud_vm_name=ansible-test-walkthrough --check
ansible-playbook -i localhost, examples/provision.yml \
  -e hypercloud_template_id=42 -e hypercloud_vm_name=ansible-test-walkthrough
ansible-playbook -i localhost, examples/provision.yml \
  -e hypercloud_template_id=42 -e hypercloud_vm_name=ansible-test-walkthrough
```

Choose a fresh, unique test name. The apply result includes `provisioned.vm_id`;
save that ID for cleanup. Check mode does not allocate an ID. Repeating the same
configuration should return the same VM and `changed=0`. Template-based creation
inherits disks and NICs; it does not ensure a particular existing VM power state.

For sizing updates, metadata, SSH keys, context, and disruption controls, use
[Provisioning.md](Provisioning.md). Resizing a running VM requires explicit
`allow_shutdown: true`; this walkthrough does not silently stop one for resizing.
Creation/context behavior still needs live validation for your selected template.

## 9. Remove the disposable VM

First read back the VM by its newly returned ID and confirm its name. Replace
`101` with that saved ID in all commands below:

```sh
ansible-playbook -i localhost, examples/quickstart.yml -e hypercloud_vm_id=101
ansible-playbook -i localhost, examples/delete_vm.yml -e hypercloud_vm_id=101 --check
ansible-playbook -i localhost, examples/delete_vm.yml -e hypercloud_vm_id=101
```

The default disk policy is `preserve_persistent`. Deletion fails if the module
cannot establish that all disks are persistent. If this disposable VM's
nonpersistent disks can be discarded, explicitly select that policy, preview,
then apply and repeat:

```sh
ansible-playbook -i localhost, examples/delete_vm.yml -e hypercloud_vm_id=101 \
  -e hypercloud_disk_policy=discard_nonpersistent --check
ansible-playbook -i localhost, examples/delete_vm.yml -e hypercloud_vm_id=101 \
  -e hypercloud_disk_policy=discard_nonpersistent
ansible-playbook -i localhost, examples/delete_vm.yml -e hypercloud_vm_id=101 \
  -e hypercloud_disk_policy=discard_nonpersistent
```

Repeated deletion should report no change. The collection does not explicitly
delete backing images; the platform's termination/storage effects must be
verified on your deployment. Do not use an unrelated VM ID to try this step.

## 10. Explore the remaining modules

Every shipped module includes argument documentation, examples, and return
fields accessible with `ansible-doc`. Start with the [complete module
index](README.md#module-index) and [management guide](Management.md):

```sh
ansible-doc -l hypercloud.ansible
ansible-doc hypercloud.ansible.vm_disk
ansible-doc hypercloud.ansible.vm_nic
ansible-doc hypercloud.ansible.template
ansible-doc hypercloud.ansible.quota
```

Use the provisioning result's `vm_id` for subsequent attachment and snapshot
tasks. Infrastructure/tenant lifecycle modules return `resource_id`; VM child
modules take `item_id` to select an existing disk, NIC, snapshot, or schedule.
Legacy prerequisite discovery uses names such as `template_id`; the new Phase 4
discovery modules use `resource_id`. Read each module's arguments before wiring
those IDs together. Restores, migrations, host state changes, and tenant
administration have additional limits documented in the management guide.

For your own playbooks, use fully qualified module names and configure only the
modules you call. For example, this applies TLS preferences to both tasks:

```yaml
- name: Read and power-manage a VM through the API
  hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{ ansible_playbook_python }}"
  module_defaults:
    hypercloud.ansible.vm_info:
      validate_certs: "{{ hypercloud_validate_certs | default(true) | bool }}"
    hypercloud.ansible.vm_power:
      validate_certs: "{{ hypercloud_validate_certs | default(true) | bool }}"
  tasks:
    - hypercloud.ansible.vm_info:
        vm_id: "{{ hypercloud_vm_id }}"
    - hypercloud.ansible.vm_power:
        vm_id: "{{ hypercloud_vm_id }}"
        state: running
```

Place this play's settings in its own `group_vars/all.yml` or pass a variable
file. Module defaults apply to the named modules within the play; they do not
configure the inventory plugin. See Ansible's
[module defaults documentation](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_module_defaults.html).

## 11. Run automated checks

For development checks that use a temporary collection install and local HTTPS
fixtures, with no live HyperCloud access:

```sh
python -m pip install -r requirements-dev.txt
python scripts/check.py
python scripts/check.py --sanity
```

For optional live acceptance, the repository includes:

| Playbook | What it exercises | Selection |
| --- | --- | --- |
| `tests/integration/power.yml` | Power transitions, repeat idempotency, check mode, attempted restoration | Explicit disposable VM; commands in [Ansible.md](Ansible.md) |
| `tests/integration/provision.yml` | Create, resize, repeat, delete, guarded cleanup | Explicit disposable template and fresh VM name; [Provisioning.md](Provisioning.md) |
| `tests/integration/management.yml` | New group lifecycle, metadata, idempotency, guarded cleanup | Explicit fresh group and opt-in variables; [Management.md](Management.md) |

These live tests make changes. They are separate from the offline checks and
need the roles/permissions for their operations. Tests outside `examples/` do
not automatically inherit `examples/group_vars/all.yml`; follow each test's
certificate-variable instructions.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Missing role `meta/main.yml` | Use `ansible-galaxy collection install ...`, including `collection` |
| Archive missing | Build it on this machine; verify the filename/version from `galaxy.yml` |
| Module/plugin cannot be resolved | Activate the same environment; run `ansible-galaxy collection list hypercloud.ansible` and `ansible-doc`; reinstall the archive after source changes |
| Old behavior after editing source | Rebuild and reinstall with `--force`; collection modules run from their installed copy |
| Unsupported Python/Ansible | Check `python --version` and `ansible --version`; use Python 3.12+ and ansible-core 2.21 |
| Certificate verification fails | Establish certificate trust, or set each lab-only scope as described in step 4 |
| Login options conflict | Unset token when using username/password, or unset both login variables when using a token |
| 401 / 403 | Check authentication versus resource permissions; VM access does not imply host or tenant administration access |
| Inventory is empty | Check source parsing warnings, endpoint/account, `include_vms`, and whether that account sees VMs |
| Inventory works but SSH fails | Inspect `ansible_host`; configure the guest SSH user/key separately; an API operation needs no guest SSH |
| VM lookup is ambiguous | Use an explicit VM/resource ID; names can repeat across owners/groups |
| A wait times out | Read the current resource; inspect `submitted`, `outcome_unknown`, last state, and pending action before retrying |
| Clipboard/X11 error | Run terminal commands directly; clipboard availability is separate from the collection's HTTPS API client |

For details beyond the walkthrough, use the [documentation index](README.md),
[example catalog](../examples/README.md), and [resource coverage](resource_coverage.md).
