# Preparing and publishing a release

This guide documents how a release is prepared and how its bundle is built.
Releases are published by SoftIron maintainers to GitHub and Ansible Galaxy;
contributors only need steps 1 to 3 to prepare and verify a change.

## Version and support policy

- The collection is currently pre-1.0. Minor versions can change interfaces,
  provided the generated changelog includes migration instructions. Patch
  versions should contain compatible fixes. Do not reuse a published tag.
- Runtime support is ansible-core `>=2.21.0,<2.22.0`. The controller baseline is
  Python 3.12; CI gates Python 3.12 and 3.13. Later Python/core versions need a
  deliberate matrix and metadata update before being claimed as supported.
- HyperCloud compatibility is limited to recorded live evidence, not inferred
  from offline fixtures. [API compatibility](api_compatibility.md) and
  [resource coverage](resource_coverage.md) are the support record. Provisioning
  and Phase 4 live acceptance remain pending; retain that limitation in notes.
- The release builder inserts the repository, homepage, issue-tracker, and
  versioned documentation URLs into the staged collection, using `--repository-url`
  or the GitHub Actions repository context. It does not change `galaxy.yml` in the
  checkout.

The artifact's `MANIFEST.json` contains those URLs; `RELEASE_METADATA.json`
contains its source commit, tag, repository, and dirty-preview status.
[SUPPORT.md](../SUPPORT.md) describes what to include in an issue.

## Order of operations

1. Prepare: fragments, docs, the version in `galaxy.yml`, then `antsibull-changelog release` (section 1).
2. Validate: `python scripts/check.py` (section 2).
3. Commit, then build the bundle the way the release does (section 3).
4. Merge to `master`, then tag the merged commit (section 4).

Nearly everything that can fail a release (an inconsistent changelog, a stale
install example, a leaked path or hostname, a failing test) can be checked before
the tag exists, so run steps 1 to 3 completely first: a published version cannot
be fixed afterwards.

## 1. Prepare the version and changelog

Work in a normal branch/PR before creating a tag. Use the existing Python
environment and install development tools:

```sh
. .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

Do these in order:

1. Add a YAML fragment under `changelogs/fragments/` for each change, using
   standard sections such as `minor_changes`, `bugfixes`, `security_fixes`, and
   `breaking_changes`. A fragment that is not yet listed in
   `changelogs/changelog.yaml` goes into the next release. An optional
   `release_summary` fragment gives the release a headline.
2. Set `version_added` for new modules/options and update current installation
   examples (archive names and the "Expect version" line), support policy,
   migration notes, and compatibility records.
3. Set the next semantic version in `galaxy.yml`.
4. Collect the fragments into that version's notes. This command creates the
   release entry, so it must run after step 3:

   ```sh
   antsibull-changelog release
   antsibull-changelog lint
   antsibull-changelog lint-changelog-yaml --strict changelogs/changelog.yaml
   ```

5. Review and commit `galaxy.yml`, `CHANGELOG.rst`, `changelogs/changelog.yaml`,
   `changelogs/.plugin-cache.yaml`, and the fragments together with the change.

`lint`, `lint-changelog-yaml`, and `generate` do not create a release entry. They
only check, or re-render, notes that `release` has already recorded, so on a new
version they print nothing and change nothing. Use `antsibull-changelog generate`
to regenerate `CHANGELOG.rst` after a deliberate edit to an already-prepared
version. To revise that version from its kept fragments, use
`antsibull-changelog release --version <version> --refresh --update-existing` and
review the diff. Changelog dates describe prepared release notes until the
version is actually published; update the date when finalizing.

The generator is pinned in `requirements-dev.txt`. Fragments are retained for
review. Undated implementation history for 0.1.0–0.4.0 is preserved in
[HistoricalChanges.md](HistoricalChanges.md) and `changelogs/archive/`; the
standard generated changelog starts after ancestor 0.4.0 so historical
publication dates are not invented.

## 2. Validate locally

```sh
python scripts/check.py --sanity
```

This builds/installs a temporary collection and checks unit tests, module and
inventory help, runnable example syntax, local HTTPS acceptance, release guards,
and the full Ansible sanity suite. It never runs the live integration playbooks.
Run relevant live acceptance separately on disposable resources and record the
product version, account role, commands, and results before broadening claims.

The release builder requires a clean checkout and matching tag/version/changelog.
It rejects credentials in repository URLs, stale generated notes, metadata
mismatches, and packaged local configuration/log/cache files.

## 3. Build a local release bundle

After committing the prepared changes, substitute the actual repository URL and
use the version in `galaxy.yml` (0.5.2 is shown):

```sh
python scripts/release.py --tag v0.5.2 \
  --repository-url https://github.com/SoftIron/hypercloud-ansible \
  --output dist
```

A tag need not exist yet for a local preparation build. `--tag` must match
`galaxy.yml` exactly. `--allow-dirty` is available for a local preview and records
that fact in metadata; the release pipeline never uses it. `--force` replaces
existing local output files; it does not alter any remote release or tag.

The output contains:

| File | Purpose |
| --- | --- |
| `hypercloud-ansible-0.5.2.tar.gz` | Installable collection with real project metadata |
| `RELEASE_NOTES.md` | Generated current-version notes for the release page |
| `CHANGELOG.rst` | Generated cumulative changelog |
| `RELEASE_METADATA.json` | Version/tag/commit/repository and preview status |
| `SHA256SUMS` | SHA-256 checksums for the four files above |

The builder validates the manifest and local-file exclusions, installs the final
archive offline into a temporary path, and verifies module/inventory help. It
uses Ansible's build tooling; it does not promise byte-identical gzip archives
across machines or repeated builds.

Verify the bundle on Linux, then install the exact artifact:

```sh
cd dist
sha256sum --check SHA256SUMS
ansible-galaxy collection install hypercloud-ansible-0.5.2.tar.gz --force --offline
```

On macOS, use `shasum -a 256 -c SHA256SUMS`. `dist/`, local inventory settings,
credential files, and local cache directories are excluded from builds.

## 4. Publication

Maintainers publish a release by tagging the reviewed commit. The tag must point at a
commit that is already on `master` (merge first, then tag), and it must be a new version:
the pipeline refuses both a tag that is not on `master` and a tag that already exists. SoftIron's release
pipeline then rebuilds the bundle from the public tree, creates the GitHub release
with these files attached, and publishes the collection to Ansible Galaxy.

A published Galaxy version cannot be deleted or modified. If a release is wrong,
diagnose it before assigning a new version; do not replace a published artifact.

See the official [collection distribution guide](https://docs.ansible.com/projects/ansible/latest/dev_guide/developing_collections_distributing.html)
and [changelog tooling guide](https://docs.ansible.com/projects/antsibull-changelog/changelogs/).
