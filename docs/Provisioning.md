# VM provisioning (0.3.0)

For an end-to-end first run, start with [Getting started](GettingStarted.md).
See the [documentation index](README.md) for all guides and modules.

`hypercloud.ansible.vm` ensures existence and selected configuration. It does not
enforce a running power state; use `vm_power` for that. The existing combined
`hypercloud_vm` interface is unchanged.

## Install and discover

Activate the existing environment, then build and install the updated collection:

```sh
ansible-galaxy collection build --output-path /tmp --force
ansible-galaxy collection install /tmp/hypercloud-ansible-0.6.0.tar.gz --force
ansible-playbook -i localhost, examples/discovery.yml
```

Use the same connection environment variables as Phase 2. The example reads
`hypercloud_validate_certs`, including your local `examples/group_vars/all.yml`.
The collection artifact excludes that local configuration and `test.txt`.

Discovery modules return raw API objects and support ID, exact name, user ID,
and group ID filters. Templates and datastores use the singular `template` and
`datastore` list envelopes in the pinned v2 bindings; module results normalize
these to `templates` and `datastores`. Network/image results are `networks` and
`images`. An ID and a name cannot be combined in discovery modules.

## Create and repeat

Choose a template containing the desired disks, networks, guest image, and
contextualization support. Inspect its raw data with `template_info` as needed.

```sh
ansible-playbook -i localhost, examples/provision.yml \
  -e hypercloud_template_id=42 -e hypercloud_vm_name=ansible-test-app \
  --check --diff

ansible-playbook -i localhost, examples/provision.yml \
  -e hypercloud_template_id=42 -e hypercloud_vm_name=ansible-test-app
```

Repeat the second command: it should report no changes. The first run returns
`vm_id` for subsequent tasks. In check mode a predicted new VM has no allocated
ID and reports `completed: false` without submitting creation.

```yaml
- name: Ensure an application VM exists
  hypercloud.ansible.vm:
    name: app01
    template_id: 42
    cpu: 1.0
    vcpu: 2
    memory: 2048
    metadata:
      ENVIRONMENT: development
  register: app
```

Instantiation uses `PATCH /v2/cloud/template/{id}/instantiate` with name,
serialized data overrides, hold, and disk_copy. By default disks and NICs come
from the selected template.

Supply `nics` and/or `disks` to override them at creation:

```yaml
- hypercloud.ansible.vm:
    name: web01
    template_id: 42
    nics:
      - network_id: 5
        security_groups: [0, 12]
    disks:
      - image_id: 17
        size: 51200   # MiB
      - size: 102400  # volatile disk
```

To bring an existing VM in line, set `reconcile_children: true` with `nics` and
`disks`. This is additive: missing NICs and disks are attached, missing NIC
security groups are added through
`POST /v2/cloud/instance/{id}/nic/{nic}/security-group/{sg}`, and smaller disks
are grown. NICs match by network ID (and MAC if given); disks match by `target`
or, without one, `image_id`. Nothing is detached, shrunk, or has a security group
removed, and attributes that cannot change in place (NIC IP/model/method, disk
image) fail instead of being replaced. `vm_nic` also accepts `security_groups`
for the same additive behavior on a single NIC.

Place a new VM in an existing VM group with `vm_group: {group_id: 9, role: web}`
(sent as a `VMGROUP` vector; creation-only). Create groups with the `vm_group`
module, for example `roles: [{name: web, policy: anti_affined}]`. Group
endpoints come from the pinned Manifold source (`/v2/cloud/instance-group`);
role/affinity round trips are not yet live-validated.

Each list is sent as repeated `NIC = [...]` / `DISK = [...]` vectors in the
instantiate data and replaces the template's whole list of that kind, so list
every NIC or disk wanted. These options are creation-only: on later runs the
count and observable fields (network, security groups, size) must match or the
module fails. Use `vm_nic` and `vm_disk` to change an existing VM. The Manifold
`data` field is an opaque template string, so server-side handling of NIC/DISK
overrides is not verified offline; confirm on a disposable template.
`hold` and `disk_copy` are creation-only flags. By default, hold is false and
platform scheduling determines the resulting power state.

An explicit `vm_id` selects an existing VM and can be combined with `name` to
rename it. A missing explicit ID fails for `present`, rather than allocating a
replacement. Name lookup rejects multiple live matches. Optional `user_id` and
`group_id` filter existing VM selection, including explicit IDs. Creating with
owner/group filters is rejected: instantiation uses the authenticated owner,
and this phase does not change ownership. Omit those filters for initial
creation, then manage the returned ID.

Terminated `done` records do not prevent reusing a name. A supplied template ID
on an existing VM must match its recorded origin; mismatches or missing origin
fail. There is no automatic replacement or recreation.

## Updates and placement

Only supplied CPU, VCPU, memory, name, metadata keys, and scheduler expressions
are managed. Unspecified fields are preserved. `metadata: {}` manages no keys;
it does not delete existing attributes. Keys are normalized to uppercase and
reserved structural keys are rejected.

```yaml
- name: Increase memory, allowing a running VM to shut down
  hypercloud.ansible.vm:
    vm_id: "{{ app.vm_id }}"
    memory: 4096
    allow_shutdown: true

- name: Set metadata and requirements for future scheduling
  hypercloud.ansible.vm:
    vm_id: "{{ app.vm_id }}"
    metadata:
      ENVIRONMENT: production
    scheduling_requirements: 'CLUSTER_ID = 5'
```

Resizing requires an off or undeployed VM. A running VM requires explicit
`allow_shutdown: true` and `wait: true`: the module powers off, resizes, verifies
managed fields, and resumes it. Other inactive states must first be transitioned
using `vm_power`. A failed multi-step update may leave the VM powered off or
partially updated; completed actions and failure context are returned. No
rollback or retry of an uncertain mutation is attempted.

CPU allocation may be fractional; VCPU and memory must be positive integers.
Memory is expressed in MiB. `enforce_capacity` defaults to true. Resize uses
`/instance/{id}/size`, rename uses `/name`, and user metadata uses `/template`
with merge=true. Metadata and placement updates do not require shutdown.

`scheduling_requirements` and `datastore_requirements` store the platform's
`SCHED_REQUIREMENTS` and `SCHED_DS_REQUIREMENTS` expressions. They affect future
scheduler decisions; they do not migrate a running VM, move storage, reserve
capacity, or enforce a particular host retrospectively. Direct placement and
migration operations are available through the focused modules in [Management.md](Management.md).

## Context, scripts, and SSH keys

`context` accepts scalar contextualization attributes at creation. Supply a
complete intended context vector when overriding a template; this collection
does not promise that a partial context preserves inherited guest settings.
`ssh_public_key` sets `SSH_PUBLIC_KEY` within that vector. `user_data` is a startup
script encoded as `START_SCRIPT_BASE64`, matching the HyperShell convention.
It is not automatically converted into cloud-init YAML. For cloud-init, use the
context fields and guest integration supported by the selected template.

When repeated, supplied context keys must match the observed VM context.
In-place context, script, and SSH-key changes are rejected. Automatic recreation
is not supported. Guest execution and cloud-init processing require live
validation and are not established by observing the context fields alone.

The module returns a VM summary with identity, state, and sizing, omitting raw
user templates and context. Diff mode redacts metadata/context values while
showing changed keys. Sensitive input values, including encoded startup scripts,
are registered for error/output redaction. Discovery modules still return raw
API objects and should be handled as deployment data.

## Deletion and disks

```yaml
- name: Remove a disposable VM, allowing disposal of nonpersistent disks
  hypercloud.ansible.vm:
    vm_id: "{{ app.vm_id }}"
    state: absent
    disk_policy: discard_nonpersistent
```

Default `disk_policy: preserve_persistent` rejects deletion unless the returned
disk list is empty or every disk is explicitly marked persistent. Missing or
unclassified disk metadata is rejected. `discard_nonpersistent` opts into
platform cleanup of nonpersistent disks and VM-local state. Termination uses
`terminate`, or `terminate-hard` with explicit `force: true`. A VM in a failure state,
such as `boot_failure`, is deleted only with `force: true`, through the administrative
`delete` recovery operation.

The module never calls image-delete or image-backup APIs. Persistent image
retention depends on the platform and template's disk configuration; this is not
a backup or an all-disks preservation guarantee. Instantiation with disk_copy
can create backing images which this module does not subsequently garbage
collect. Images and templates are not deleted by explicit collection requests.

Absent accepts HTTP 404 or state `done` as completed; retained history does not
need to disappear. Repeated deletion reports `changed: false`. The module waits
for an already-observed transition to settle without resubmitting termination.

## Waiting, errors, and concurrency

`wait` defaults to true with `wait_timeout: 300` and `poll_interval: 2`. The
monotonic budget covers lookup, authentication, mutations, and polling; each
request is capped by the remaining budget. Creation tolerates initial GET 404
responses for the returned ID while it becomes visible. Updating an existing VM
does not treat an unexpected 404 as successful convergence.

With `wait: false`, accepted changes return `completed: false` with the last
observed summary. A successful wait verifies a stable state plus managed
configuration. Check mode reads and plans without polling or resource writes.

Results contain `vm_id`, `vm`, `actions`, `submitted`, `mutation_attempted`,
`outcome_unknown`, and `completed`. Failures retain completed actions, the pending
action, last observed state, and HTTP status where available. An uncertain
mutation reports changed and fails without replay; inspect by name/ID before
retrying, especially after creation with a lost or invalid response.

The deprecated v2 bindings return a template-instantiation VM ID under the key
`template`; current bindings use `instance`. Both unambiguous integer forms are
accepted. Waiting verifies the returned VM's name before further actions.
Conflicting/missing IDs fail after recording that creation was accepted.

The API contract does not establish an atomic create-if-absent or idempotency
key. This collection does not lock concurrent controllers. Serialize tasks for
the same scoped name and inspect uncertain creations before rerunning. Scoped
lookup and single-invocation retry protection do not guarantee global uniqueness.

## Live acceptance test

The offline check harness exercises the complete lifecycle through a local
HTTPS API and installed Ansible module payloads. New provisioning operations
have not yet been tested against the user's live HyperCloud deployment.

To run the opt-in live acceptance test, choose a small disposable template
whose inherited disks/NICs and resulting VM may be created and deleted:

```sh
ansible-playbook -i localhost, tests/integration/provision.yml \
  -e hypercloud_test_template_id=42 \
  -e hypercloud_test_vm_name=ansible-test-phase3 \
  -e hypercloud_test_validate_certs=false
```

The test refuses an existing live VM with that name. It predicts creation,
creates and repeats unchanged, increases memory by 128 MiB with shutdown opt-in,
repeats unchanged, deletes and repeats unchanged. Its cleanup block deletes only
a successfully created and verified VM. If creation fails with an uncertain
outcome, inspect the returned ID/name manually. The test permits disposal of
nonpersistent disks; persistent backing-image cleanup remains platform-specific.
Record product version, account role, observed response envelopes, and results
in the compatibility notes after the live run.
