# HyperCloud Ansible collection

For an end-to-end first run, start with [Getting started](GettingStarted.md).
See the [documentation index](README.md) for all guides and modules.

`hypercloud.ansible.hypercloud_vm` uses the same Manifold endpoints as HyperShell. It runs
with Python and ansible-core, with no additional HTTP library or PowerShell dependency.

From the repository root:

Use Python 3.12 or newer for the controller environment. macOS's default
`python3` may be Python 3.9, which cannot install `ansible-core>=2.21`.
If necessary, install Python 3.12 with `brew install python@3.12`.

```sh
python3.12 -m venv .venv-ansible
source .venv-ansible/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
export HYPERCLOUD_URL=https://cloud.example.com
export HYPERCLOUD_USERNAME=admin
read -s HYPERCLOUD_PASSWORD
export HYPERCLOUD_PASSWORD
```

If an existing `.venv` uses Python 3.9, create this new environment with the explicit
Python version. Upgrading pip alone does not change the environment's Python version.

Build and install the collection from the checkout before running examples:

```sh
ansible-galaxy collection build --output-path /tmp
ansible-galaxy collection install /tmp/hypercloud-ansible-0.6.0.tar.gz
ansible-playbook -i localhost, examples/vms.yml
```

Use `hypercloud.ansible.hypercloud_vm` in playbooks. The checkout's `library/`
entry point preserves the short name `hypercloud_vm` when running from this
repository, or with `ANSIBLE_LIBRARY` pointing to its `library` directory. It
requires the collection to be installed; copying that file alone is no longer a
standalone installation method. The legacy entry point calls the same shared implementation, so fixes apply
to both names. Use the collection name with `ansible-doc` for full documentation.

Use Ansible Vault for credentials stored in playbooks or variable files.

## Listing and power actions

Use `state: info` (the default) to list VMs. Add `vm_id` to retrieve one VM,
or `name` for an exact, case-sensitive name filter. These filters are mutually exclusive.
An empty list is a successful result; a nonexistent ID is an API error.

```yaml
- name: Manage a VM
  hosts: localhost
  connection: local
  gather_facts: false
  vars:
    ansible_python_interpreter: "{{ ansible_playbook_python }}"
  tasks:
    - name: Ensure VM is running
      hypercloud.ansible.hypercloud_vm:
        api_url: "{{ lookup('ansible.builtin.env', 'HYPERCLOUD_URL') }}"
        username: "{{ lookup('ansible.builtin.env', 'HYPERCLOUD_USERNAME') }}"
        password: "{{ lookup('ansible.builtin.env', 'HYPERCLOUD_PASSWORD') }}"
        vm_id: 36
        state: running
      register: vm_result
```

| `state` | Manifold action | Behavior |
| --- | --- | --- |
| `info` | GET only | Returns matching VMs; `changed: false` |
| `running` | `resume` | Skips an active VM with `lcm_state: running` |
| `poweredoff` | `poweroff` | Skips a VM with `state: poweroff` |
| `stopped` | `stop` | Stops and undeploys, matching HyperShell's `-Undeploy`; skips `state: stopped` |
| `rebooted` | `reboot` | Requires a running VM; always reports changed |

Set `force: true` with `poweredoff` or `rebooted` to send `poweroff-hard` or
`reboot-hard`. All power operations require an explicit `vm_id`.
Connection arguments fall back to `HYPERCLOUD_URL`, `HYPERCLOUD_USERNAME`,
`HYPERCLOUD_PASSWORD`, and `HYPERCLOUD_TOKEN`. Explicit arguments take precedence.
Unset login environment variables when switching to token authentication.

You can supply `token` instead of both `username` and `password`; token authentication
does not attempt to refresh an expired token.

TLS certificates are validated by default. For a trusted lab with a self-signed
certificate, pass `validate_certs: false`. `api_url` accepts an optional port,
for example `https://cloud.example.com:8443`, and must not include `/manifold-api`.
`timeout` defaults to 30 seconds per request.

The included examples accept `-e hypercloud_validate_certs=false` for a trusted
self-signed lab. For example:

```sh
ansible-playbook -i localhost, examples/syslog.yml --check -e hypercloud_validate_certs=false
```

HTTP status `-1` means no HTTP response was received. The module includes the
transport error in its failure message so certificate, DNS, and connection
failures can be distinguished.

Run your power playbook with `--check` to predict changes. Check mode still logs in
and reads VM data, but never sends a power action.

The result contains `vms` (unaltered API objects), `action` (requested or predicted
action, otherwise null), and `response` (the action response, otherwise null).
Power operations return when the API accepts the request. `vms` contains the
**pre-action** state; use a subsequent info task to inspect progress. The module
does not poll for completion. Transitional or unknown states fail rather than
submitting another action. Power logic expects named string `state` and `lcm_state`
values; numeric state codes are deliberately unsupported in this starter.

## Development and validation

```sh
python scripts/check.py
python scripts/check.py --sanity
ansible-doc hypercloud.ansible.hypercloud_vm
```

Unit tests mock the Ansible and HTTP boundaries. Local HTTPS runtime checks also
exercise installed module payloads, inventory, and legacy entry points. They cover authentication,
401 refresh, listing, action methods and bodies, unchanged results, check mode,
and failure handling. They do not verify a live HyperCloud deployment. Confirm the returned state names on your HyperCloud version
using the listing example before trying power operations.

The module uses Ansible's standard URL utilities and check mode interface; see the
[Ansible module development guidance](https://docs.ansible.com/projects/ansible/latest/dev_guide/developing_modules_best_practices.html).

## Dedicated discovery and power modules (0.2.0)

Use `hypercloud.ansible.vm_info` for reads and `hypercloud.ansible.vm_power` for
new power playbooks. Both use the existing connection arguments and environment
variables. The combined `hypercloud_vm` module and its short-name adapter keep
their prior arguments, submission-only return values, and state checks.

```yaml
- name: Discover VMs
  hypercloud.ansible.vm_info:
    name: web
  register: discovery

- name: Ensure VM is running and wait for completion
  hypercloud.ansible.vm_power:
    vm_id: 7
    state: running
    wait: true
    wait_timeout: 300
    poll_interval: 2
  register: power
```

`vm_info` returns `vms` with `changed: false`, also in check mode. Exact name
filtering can return multiple matches; no match returns an empty list. `vm_id`
and `name` are mutually exclusive, and a missing ID returns the API error.

`vm_power` requires an explicit `vm_id` and a state: `running`, `poweredoff`,
`stopped`, `suspended`, `undeployed`, or `rebooted`. `force` is valid only for
`poweredoff`, `undeployed`, and `rebooted`. Requesting `running` releases a held VM.
It supports the documented v2 `off` state and the starter's `poweroff` alias.
Stopped/off/suspended/undeployed states are stable only with `lcm_state: init`;
running requires `state: active` and `lcm_state: running`.

Waiting defaults to true, with a 300-second budget and 2-second poll interval.
`wait_timeout` covers initial reads, authentication, action submission, and polls.
Each request's socket timeout is capped by both `timeout` and the remaining
budget; the budget is checked between requests and observations. Waiting does
not establish guest network connectivity or application readiness.

An existing known transition is allowed to settle before the module decides
whether an action is needed. If it reaches the desired state, this invocation
returns `changed: false` without submitting anything. Otherwise, it submits one
appropriate action from a supported stable state and observes the target. It
never resubmits while polling. Check mode reads once and predicts without
waiting or mutating; a transitional VM in check mode fails without a prediction.
Unknown values, numeric states, terminal states, and failure states fail closed.

Reboot is an action that reports changed on each successful invocation. It
requires explicit `wait: false`: the v2 action response provides no completion
job identifier, and an unchanged running state cannot prove a reboot occurred.
This combination is rejected before contacting the API when `wait: true`.

```yaml
- name: Request reboot without claiming completion
  hypercloud.ansible.vm_power:
    vm_id: 7
    state: rebooted
    wait: false
```

The power result includes:

| Field | Meaning |
| --- | --- |
| `vm_id`, `vm` | Requested ID and last observed raw VM object |
| `action`, `response` | Predicted/submitted API action and raw action response |
| `submitted` | A successful HTTP action response was received |
| `mutation_attempted` | The action request path was entered |
| `outcome_unknown` | A failed request may have been accepted by the server |
| `completed` | The desired stable state was observed |
| `vm_observation` | `current`, `pre_action`, or `final`, describing the VM snapshot |

With `wait: false`, a submitted action returns `completed: false` and a
`pre_action` snapshot. A predicted change has `submitted: false` and
`completed: false`. An already-satisfied desired state returns `completed: true`.

Operation failures include `vm_id`, `last_state`, `last_lcm_state`, action and
mutation context, and HTTP status where available. Failures after an accepted
action retain `changed: true`. Transport failures or server errors during an
action report `outcome_unknown: true` and `changed: true`; inspect the VM before
retrying. Explicit HTTP rejection such as 403 reports no accepted mutation.
Malformed JSON after HTTP success retains `submitted: true`. No transport or
server error causes an automatic replay; the existing one-time reauthentication
on HTTP 401 remains supported.

Run `examples/power.yml` to discover VMs. Supply `-e hypercloud_vm_id=7` to also
start a chosen VM. Use `--check` to predict the power change.

## Opt-in live verification

After installing the collection, select a disposable VM whose power may be
changed, set the normal connection environment variables, then run:

```sh
ansible-playbook -i localhost, tests/integration/power.yml -e hypercloud_test_vm_id=7
```

The live test reads the initial state, exercises running/poweredoff/stopped,
checks idempotency and check mode, and attempts to restore the initial power
state in an `always` block. It requires an initially stable running, off, or
stopped VM. It does not create or delete VMs. If the deployment reports a failure
state, restoration can also fail and must be inspected. Record the product
version and result in `docs/api_compatibility.md`; the offline suite never runs
this playbook against a deployment.

## Provisioning (0.3.0)

See [the provisioning guide](Provisioning.md) for `vm`, prerequisite discovery,
create/update/delete examples, disk policy, and opt-in live acceptance tests.

## Infrastructure and tenant management (0.4.0)

See [Management.md](Management.md) for the Phase 4 module catalog, attachment and
snapshot semantics, host/migration limits, tenant administration, and the
disposable-group acceptance test. New discovery modules use `resource_id`; the
Phase 3 discovery interfaces retain their existing resource-specific arguments.
