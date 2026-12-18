# HyperCloud Ansible collection

`hypercloud.ansible` manages HyperCloud through its Manifold API. Version 0.5.0
added sanitized inventory, stable endpoint-scoped identities, constructed groups,
filters, caching, and a documented release process alongside the existing VM,
infrastructure, and tenant modules; 0.5.1 added VM NICs, disks, and VM groups; and
0.5.2 adds additive reconciliation of an existing VM's NICs and disks. See
[CHANGELOG.rst](CHANGELOG.rst) for changes
and [Inventory migration](docs/Inventory.md#stable-identities-and-migration)
before upgrading name-based inventory.

**Start with the [step-by-step walkthrough](docs/GettingStarted.md)** for
installation, saved configuration, discovery, dynamic inventory, VM power,
provisioning, and cleanup. The [documentation index](docs/README.md) covers every
module, and the [example catalog](examples/README.md) lists runnable playbooks.

Use Python 3.12+ and ansible-core 2.21. Install the collection from
[Ansible Galaxy](https://galaxy.ansible.com/ui/repo/published/hypercloud/ansible/):

```sh
ansible-galaxy collection install hypercloud.ansible
```

Or build and install it from a checkout of this repository:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
ansible-galaxy collection build --output-path /tmp --force
ansible-galaxy collection install /tmp/hypercloud-ansible-0.5.2.tar.gz --force
```

Set connection credentials, then run the listing example:

```sh
unset HYPERCLOUD_TOKEN
export HYPERCLOUD_URL=https://cloud.example.com
export HYPERCLOUD_USERNAME=admin
read -rs HYPERCLOUD_PASSWORD
export HYPERCLOUD_PASSWORD
ansible-playbook -i localhost, examples/quickstart.yml
```

`HYPERCLOUD_TOKEN` can replace username/password; unset login variables when using
a token. TLS certificates are validated by default. For a trusted self-signed
lab, save `hypercloud_validate_certs: false` in `examples/group_vars/all.yml`
as described in the walkthrough. Inventory uses its own `validate_certs` setting.

Use `hypercloud.ansible.vm_info` and `hypercloud.ansible.vm_power` for new tasks and
`plugin: hypercloud.ansible.hypercloud` in inventory sources. The legacy module
and inventory entry points remain available from this checkout after installing
the collection. Copying only the old module file is no longer sufficient.

- [Release and versioning process](docs/Releasing.md)
- [Support and issue reporting](SUPPORT.md)
- [Module usage and migration](docs/Ansible.md)
- [Infrastructure and tenant management](docs/Management.md)
- [Infrastructure discovery example](examples/management.yml)
- [VM provisioning guide](docs/Provisioning.md)
- [Provisioning discovery example](examples/discovery.yml)
- [Dedicated power example](examples/power.yml)
- [Dynamic inventory](docs/Inventory.md)
- [Architecture](docs/architecture.md)
- [Runtime and API compatibility](docs/api_compatibility.md)
- [Resource coverage](docs/resource_coverage.md)

Run build/install, unit, documentation, example syntax, and local HTTPS runtime
checks with `python scripts/check.py`. Add `--sanity` to run the full
`ansible-test sanity` suite, including installation of its test requirements.
These checks use a temporary collection installation and do not contact HyperCloud.
The user has confirmed a successful live power lifecycle test on one deployment;
product-version metadata remains to be recorded. See the compatibility notes.

Licensed under GPL-3.0-or-later; see [LICENSE](LICENSE).
