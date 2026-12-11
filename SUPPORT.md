# Support and issue reporting

This is a pre-1.0 collection published by SoftIron. It is not covered by a
support agreement or SLA. Start with [Getting started](docs/GettingStarted.md),
[Inventory](docs/Inventory.md), and [API compatibility](docs/api_compatibility.md).

Use the [issue tracker](https://github.com/SoftIron/hypercloud-ansible/issues).

Include the collection version, Python/ansible-core versions, HyperCloud product
version, authentication method (not its secret), account role, minimal sanitized
playbook/inventory source, command, and sanitized error/result. Explain expected
behavior and whether the same desired state changes on every invocation.
For timeouts, include `submitted`, `outcome_unknown`, and available last states.
Do not retry an uncertain mutation blindly.

Remove credentials, context/user-data, private keys, guest secrets, and sensitive
custom attributes from any output. Sanitized inventory still contains deployment
metadata. Report a suspected credential disclosure privately to the repository
maintainers rather than posting real secrets in a public issue: email security@softiron.com.

Only documented runtime combinations and recorded live behavior are supported.
Offline fixture tests do not establish compatibility with every HyperCloud
release. Development/runtime testing and distribution are described in
[Releasing](docs/Releasing.md); contributions should include relevant regression
coverage, documentation, and a changelog fragment.
