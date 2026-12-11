"""Build a validated release bundle locally; never tag, upload, or publish."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlsplit

import yaml


ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent


def run(command, cwd=ROOT, env=None, capture=False):
    return subprocess.run(list(map(str, command)), cwd=cwd, env=env, check=True,
                          text=True, capture_output=capture)


def repository_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or len(parsed.path.strip('/').removesuffix('.git').split('/')) != 2):
        raise ValueError('repository URL must be an HTTPS owner/repository URL without credentials, query, or fragment')
    return value.rstrip('/').removesuffix('.git')


def validate_release(metadata, tag, changes):
    version = metadata['version']
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?', version):
        raise ValueError('galaxy.yml version must be a supported semantic version')
    if tag != 'v' + version:
        raise ValueError('tag must match galaxy.yml exactly: v' + version)
    if version not in changes.get('releases', {}):
        raise ValueError('generate and commit the changelog for ' + version + ' before building a release')
    return version


def verify_archive(path, metadata):
    forbidden = {'.git', '.venv', '.venv-ansible', '.aws', '.env', '.agents', '.codex',
                 '.inventory_cache', '.cache', 'dist', 'test.txt', '_hypershell', '.plugin-cache.yaml'}
    with tarfile.open(path) as archive:
        names = archive.getnames()
        private = any(forbidden.intersection(Path(name).parts) for name in names)
        private = private or any(name.startswith('examples/group_vars/') for name in names)
        private = private or 'inventory_examples/local.hypercloud.yml' in names
        if private:
            raise ValueError('archive contains local/private files')
        manifest = json.load(archive.extractfile('MANIFEST.json'))['collection_info']
    for key in ('namespace', 'name', 'version', 'repository', 'issues', 'documentation', 'homepage'):
        if manifest.get(key) != metadata[key]:
            raise ValueError('archive metadata mismatch: ' + key)


def build(args):
    metadata = yaml.safe_load((ROOT / 'galaxy.yml').read_text())
    changes = yaml.safe_load((ROOT / 'changelogs/changelog.yaml').read_text())
    version = validate_release(metadata, args.tag or 'v' + metadata['version'], changes)
    repo = args.repository_url
    if not repo and os.environ.get('GITHUB_REPOSITORY'):
        repo = os.environ.get('GITHUB_SERVER_URL', 'https://github.com') + '/' + os.environ['GITHUB_REPOSITORY']
    if not repo:
        raise ValueError('set --repository-url to the real project URL; no repository URL is invented')
    repo = repository_url(repo)
    dirty = bool(run(['git', 'status', '--porcelain', '--untracked-files=all'], capture=True).stdout.strip())
    if dirty and not args.allow_dirty:
        raise ValueError('release builds require a clean checkout; --allow-dirty is for local previews only')
    commit = run(['git', 'rev-parse', 'HEAD'], capture=True).stdout.strip()
    output = Path(args.output).resolve()
    filename = '{}-{}-{}.tar.gz'.format(metadata['namespace'], metadata['name'], version)
    targets = [filename, 'RELEASE_NOTES.md', 'CHANGELOG.rst', 'RELEASE_METADATA.json', 'SHA256SUMS']
    if not args.force and any((output / name).exists() for name in targets):
        raise ValueError('release output already exists; choose another directory or use --force')
    output.mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items() if not key.startswith('HYPERCLOUD_')}
    with tempfile.TemporaryDirectory(prefix='hypercloud-release-') as temp:
        temp = Path(temp)
        run([BIN / 'antsibull-changelog', 'lint'], env=env)
        run([BIN / 'antsibull-changelog', 'lint-changelog-yaml', '--strict', ROOT / 'changelogs/changelog.yaml'], env=env)
        generated = temp / 'CHANGELOG.rst'
        run([BIN / 'antsibull-changelog', 'generate', '--output', generated, '--output-format', 'rst'], env=env)
        if generated.read_bytes() != (ROOT / 'CHANGELOG.rst').read_bytes():
            raise ValueError('CHANGELOG.rst is stale; run antsibull-changelog generate and commit it')
        run([BIN / 'antsibull-changelog', 'generate', version, '--only-latest', '--output', temp / 'RELEASE_NOTES.md',
             '--output-format', 'md'], env=env)
        run([BIN / 'ansible-galaxy', 'collection', 'build', ROOT, '--output-path', temp], env=env)
        stage = temp / 'stage'
        stage.mkdir()
        with tarfile.open(temp / filename) as archive:
            archive.extractall(stage, filter='data')
        for name in ('MANIFEST.json', 'FILES.json'):
            (stage / name).unlink()
        metadata.update(repository=repo, homepage=repo, issues=repo + '/issues',
                        documentation=repo + '/blob/v' + version + '/docs/GettingStarted.md')
        (stage / 'galaxy.yml').write_text(yaml.safe_dump(metadata, sort_keys=False))
        provenance = dict(version=version, tag='v' + version, commit=commit, repository=repo, dirty_preview=dirty)
        (stage / 'RELEASE_METADATA.json').write_text(json.dumps(provenance, indent=2) + '\n')
        built = temp / 'bundle'
        built.mkdir()
        run([BIN / 'ansible-galaxy', 'collection', 'build', stage, '--output-path', built], cwd=temp, env=env)
        verify_archive(built / filename, metadata)
        collections = temp / 'collections'
        env.update(ANSIBLE_COLLECTIONS_PATH=str(collections), ANSIBLE_LOCAL_TEMP=str(temp / 'ansible-tmp'))
        run([BIN / 'ansible-galaxy', 'collection', 'install', built / filename, '-p', collections, '--offline'], cwd=temp, env=env)
        run([BIN / 'ansible-doc', '-t', 'inventory', 'hypercloud.ansible.hypercloud'], cwd=temp, env=env, capture=True)
        run([BIN / 'ansible-doc', 'hypercloud.ansible.vm_info'], cwd=temp, env=env, capture=True)
        assets = {filename: (built / filename).read_bytes(), 'RELEASE_NOTES.md': (temp / 'RELEASE_NOTES.md').read_bytes(),
                  'CHANGELOG.rst': generated.read_bytes(), 'RELEASE_METADATA.json': (stage / 'RELEASE_METADATA.json').read_bytes()}
        for name, content in assets.items():
            (output / name).write_bytes(content)
        sums = ''.join(hashlib.sha256(content).hexdigest() + '  ' + name + '\n' for name, content in sorted(assets.items()))
        (output / 'SHA256SUMS').write_text(sums)
    print('Release bundle ready at ' + str(output) + '; nothing was tagged, uploaded, or published.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', help='must equal v followed by galaxy.yml version')
    parser.add_argument('--repository-url', help='actual HTTPS owner/repository URL; defaults to GitHub Actions context')
    parser.add_argument('--output', default='dist', help='local output directory')
    parser.add_argument('--allow-dirty', action='store_true', help='local preview only; records dirty state in release metadata')
    parser.add_argument('--force', action='store_true', help='replace existing local bundle files')
    args = parser.parse_args()
    try:
        build(args)
    except (ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, 'Release preparation failed: ' + str(exc) + '\n')


if __name__ == '__main__':
    main()
