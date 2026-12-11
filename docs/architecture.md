# Architecture

The collection contains inventory, dedicated `vm_info` and `vm_power` modules,
the template-based `vm` provisioning module, prerequisite discovery modules,
and the compatible combined `hypercloud_vm` module.

`plugins/module_utils/client.py` owns HTTPS requests, authentication, one-time
401 refresh, JSON parsing, and VM/host response envelopes. It uses Ansible's
`open_url` transport without depending on `AnsibleModule`. Redirects and netrc
credential lookup are disabled; TLS validation defaults to enabled. Passwords,
tokens, and encoded login credentials are redacted from transport errors. There
is no generic retry of failed mutations or transport failures.

`ManifoldError` carries sanitized messages, optional HTTP status, and a changed
flag when a successful mutation returns malformed JSON. Module adapters translate
it to `fail_json`; inventory translates it to `AnsibleParserError`. Modules also
register issued tokens and encoded login credentials with Ansible's no-log filter.

The inventory uses Ansible's Constructable and Cacheable interfaces. Pure
helpers in `inventory_data.py` remove known sensitive fields before filtering,
projection, export, and optional persistence. Stable endpoint/type/ID hostnames
are the default; name mode is an explicit compatibility option. Cache keys
isolate source, endpoint, principal, TLS preference, and export policy. Only
sanitized selected records are cached; custom composition runs after loading.
Inventory output still contains deployment metadata and may contain custom
attributes whose sensitive meaning cannot be inferred.

`plugins/module_utils/vm.py` holds the shared VM module implementation, called
by both the collection module and the legacy `library/` entry point.

The module preserves existing submission-only semantics: returned VM records
precede power actions. A successful action does not establish its completion.

The Phase 1 sanity exception in `tests/sanity/ignore-2.21.txt` preserves the
existing `state: info` choice, which Ansible discourages for new modules. Phase 2
introduces dedicated discovery without silently breaking existing playbooks.

`states.py` classifies the pinned v2 named states and preserves the starter's
poweroff alias in the new power module. `power.py` reconciles one explicit VM ID,
waits for observed transitions to settle, submits at most one accepted action,
and tracks mutation outcomes through failures. `wait.py` provides one monotonic
budget, propagated through client reads, login/401 refresh, action submission,
and polling. Client request timeouts shrink to the remaining budget.

No job endpoint is invented: v2 responses expose an instance ID and completion
is observed through VM state. Reboot requires submission-only behavior because
this state contract cannot establish reboot completion. The legacy implementation
in `vm.py` remains unchanged; it does not opt into the new state or wait behavior.

`resources.py` handles v2 resource envelopes and scoped VM identity. Name lookup
rejects multiple live matches and then reads the selected ID before reconciling.
`reconcile.py` normalizes only managed fields, validates scalar template inputs,
escapes template strings, and produces redacted diffs and safe VM summaries.
`provision.py` coordinates template instantiation, user-template merges, rename,
resize, disruption-controlled power changes, and disk-policy-gated termination.
It propagates a shared deadline through lookup, login, mutations, and polls and
retains partial progress when a subsequent step fails.

Provisioning uses source-template inheritance for NICs and disks. Startup context
is create-only; changing a source template does not replace existing VMs. Future
scheduling requirements do not perform migration. Phase 4 supplies explicit
ownership, attachment, snapshot, and image lifecycle modules; provisioning does
not invoke them implicitly. The collection
does not provide cross-controller locking or an atomic create-if-absent API.

Phase 4 adapters in `phase4.py` supply focused argument contracts to
`resource_crud.py`, `vm_children.py`, and `administration.py`. Shared
`operations.py` accounts for accepted, predicted, and uncertain mutations and
preserves partial progress under a single deadline. `template_data.py` renders
escaped scalar/vector attributes and compares only managed observable fields.
There is no user-supplied endpoint or arbitrary HTTP dispatcher. Restores and
opaque password rotation report submission rather than unprovable completion.

`envelopes.py` unifies list validation: explicit null pools are empty, missing
or malformed pools fail, and metadata signaling further pages fails without
inventing unsupported pagination calls. `scripts/release.py` prepares a local
bundle with actual repository metadata, generated notes, provenance, checksums,
and an offline install check. Maintainers' release pipeline builds it from the
public tree, then publishes the GitHub release and the Galaxy collection.
