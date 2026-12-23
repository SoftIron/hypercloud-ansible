# Compatibility

## Runtime target

The collection requires Python 3.12+ and ansible-core >=2.21.0,<2.22.0. CI is configured to exercise Python
3.12 and 3.13 with the 2.21 release series. Older runtime combinations are not
validated. Collection runtime metadata is the installation contract;
requirements.txt describes the development environment.

## Verified source contract

Phase 2 checks the public Manifold **v2** client definitions at commit
`ef6f41abd530f0c5f02e295fb733a0cc6c85389f`, retrieved on 2026-10-15:

- [VM states and history](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/instance/instance.go)
- [Lifecycle states](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/enums.go)
- [VM fields](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/payloads.go)
- [Action request and supported action strings](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/requests.go)
- [Action response](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/responses.go)
- [GET and PATCH methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_instance.go)

The bindings identify named enum values and expose text marshaling for their JSON
representation. A small fixture in `tests/fixtures/manifold_v2_contract.json`
records the state names and provenance. It is a source contract, not a captured
live response or a complete server transition specification. Polling behavior
is tested with representative sequences of those states.

`vm_power` accepts `off` and the starter alias `poweroff`, and requires named
string `state`/`lcm_state` fields. It recognizes known transitional values and
fails on numeric or unsupported values, `done`, `cloning_failed`, `unknown`, and
LCM failure states. Stable off/stopped/suspended/undeployed states require LCM
`init`; running requires active/running. Since 0.6.0, requesting `running` releases a held VM.

The action response contains an instance ID rather than an operation/job ID.
The new power module polls the existing GET-by-ID route. Reboot completion is
not verified from this contract, so reboot requires `wait: false`; a running
observation alone does not prove completion. The legacy module retains its
starter behavior, including submission-only returns and its older state checks.

## Live compatibility status

On 2026-10-15, the user confirmed that the opt-in live lifecycle test passed on
their deployment after confirming a real VM power-on transition. This is
user-reported validation; the complete lifecycle test output was not independently
reviewed. Earlier `test.txt` output confirmed live discovery and an unchanged
running-state result.

| Evidence | Result |
| --- | --- |
| VM discovery and already-running check | Confirmed in reviewed test output |
| VM power-on transition | User confirmed |
| Full lifecycle test: start, power-off, stop, idempotency, check mode | User reported successful completion |
| Initial-state restoration | Included in the test; not separately observed |
| HyperCloud product version / schema revision | Not recorded |
| Account role / authentication method | Not recorded |
| Certificate validation | Disabled for these lab tests |

This establishes a successful user-reported test on one deployment, without a
version-wide compatibility claim.
The routes remain `/manifold-api/login` and `/manifold-api/v2/cloud/...`. API path
version v2 is not a HyperCloud product version. Authentication retains the
starter's `Authorization: token ...` behavior; newer public client code uses
Bearer authentication. This phase verifies state/action definitions and does
not claim compatibility with every server authentication configuration.

The opt-in test `tests/integration/power.yml` exercises start, power-off, stop,
idempotency, and check mode on an explicitly selected disposable VM and attempts
to restore its initial power state. It is not part of the offline suite.

For subsequent live tests, record product release, schema revision, account role,
authentication method, and lifecycle output here. The published v2 code
is now under `deprecated/v2`; no claim is made about newer API route versions.

## Provisioning contract (0.3.0)

Provisioning is implemented against the same pinned v2 binding revision. These
additional definitions were inspected locally from the public repository:

- `service_template.go`: template list/read and PATCH template/{id}/instantiate.
- `requests.go`: InstantiateTemplateRequest (name, data, hold, disk_copy),
  ResizeInstanceRequest (template, enforce_capacity), merge user-template update,
  rename, and the terminate/terminate-hard action strings.
- `responses.go`: singular template/datastore list envelopes and the deprecated
  InstantiateTemplateResponse VM ID field named `template`. Current nondeprecated
  response definitions use `instance`; both unambiguous integer forms are handled.
- `payloads.go` and `instance/instance.go`: owner/group fields, template origin,
  sizing, context/user-template fields, and disk persistence flags.
- `service_instance.go`: PATCH /size, /template (merge), /name, and /action.

The creation response ID is checked against the requested VM name while waiting.
Disk and NIC configuration is inherited from the selected source template unless the `nics`/`disks` options send NIC/DISK vectors in the instantiate `data` (offline-tested only).
The module does not request image deletion; platform termination behavior for
persistent images and copied disks must be confirmed on the target deployment.
Shutdown-controlled resize and creation-context round trips are offline-tested,
not yet live-validated.

The opt-in provisioning test is `tests/integration/provision.yml`. Phase 2 live
power confirmation does not establish live provisioning, resize, metadata,
context, or disk-retention compatibility. Record those results separately after
running against a disposable template and inspecting its storage behavior.

## Infrastructure and tenant contract (0.4.0)

Phase 4 uses the same pinned `deprecated/v2/cloud` revision. The source method
signatures, HTTP verbs, and route builders are recorded in
`tests/fixtures/manifold_v2_phase4.json`. Request/response fields were checked
against `requests.go`, `responses.go`, the matching resource payloads, and:

- [Instance attachment, migration, snapshot and schedule methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_instance.go)
- [Template lifecycle](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_template.go)
- [Image lifecycle](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_image.go)
- [Network methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_network.go)
- [Security-group methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_sg.go)
- [User methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_user.go)
- [Group methods](https://github.com/SoftIron/manifold-api/blob/ef6f41abd530f0c5f02e295fb733a0cc6c85389f/deprecated/v2/cloud/service_group.go)

The pinned source also includes `service_router.go`, `service_market.go`,
`service_host.go`, and `service_acl.go`. Only marketplace application
creation is nested under its parent market; see the published swagger section.
Security-group permission requests use the `perms` envelope; other supported
resources use `permissions`. Both contain optional boolean flags, so omitted
permissions are preserved. Quota API fields named `instances`/`running_instances` map to template
`VMS`/`RUNNING_VMS`; usage counters are never written.

No numeric host status is inferred from VM state constants. Image states follow
the [OpenNebula numbering](Management.md#image-states). Hosts require a deployment-verified mapping when their read state is
numeric. Snapshot
restore and password rotation remain submission-only where the contract
cannot prove completion. Dedicated API gaps are listed in
[Management.md](Management.md#further-api-coverage).

The offline tests exercise all new installed module payloads against local
HTTPS fixtures, including create/update/delete, repeat idempotency, and check
mode. Live provisioning, attachments, snapshots, migration, host changes, and
tenant operations remain unverified. The opt-in group lifecycle test is
`tests/integration/management.yml`; no target deployment was contacted while
implementing Phase 4.

## Published swagger contract (0.6.0)

The [published swagger](https://softiron.github.io/manifold-doc/) differs from the
pinned Go bindings for some v2 routes. The collection follows the swagger for:

| Operation | Route |
| --- | --- |
| Security-group rename, ownership, permissions | PATCH `/security-group/{id}/rename`, `/chown`, `/chmod` |
| Marketplace application update | PATCH `/market/app/{id}/` (trailing slash) |
| Marketplace application rename, ownership, permissions, delete | `/market/app/{id}[/name, /ownership, /permissions]` |

`tests/fixtures/manifold_v2_swagger.json` records the published v2 operations and
their source commit. The local HTTPS runtime tests reject any request outside
that list, ignoring trailing slashes. The documented exceptions are the
`v3-preview/upload` service, which was confirmed on a live deployment on
2026-12-23, and two binding-only routes: `GET /host` and `POST /host/{id}/status`. The swagger lists hosts at
`GET /compute` and publishes no host status route. No other route in this section
has a recorded live result.

## Inventory and release preparation (0.5.0)

Inventory now exports/caches sanitized records, defaults to endpoint/type/ID
names, and supports standard Ansible construction/cache interfaces. Its raw
list endpoints remain the same pinned v2 methods. Explicit null lists are empty;
missing/malformed envelopes and signaled additional pages fail. Automatic
pagination is not invented; verify total counts independently on the deployment.

Releases are built and checked on Python 3.12 with ansible-core 2.21; live
HyperCloud validation remains pending. See [Releasing.md](Releasing.md) for the
support policy, staged repository URLs, checksums, and publication.
