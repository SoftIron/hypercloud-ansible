"""Build and install into a temporary collection path, then validate that artifact."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sanity', action='store_true', help='also run the full ansible-test sanity suite (installs test requirements)')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    bin_dir = Path(sys.executable).parent

    def run(command, cwd=root, env=None, quiet=False):
        print('+ ' + ' '.join(map(str, command)), flush=True)
        if not quiet:
            subprocess.run(list(map(str, command)), cwd=cwd, env=env, check=True)
            return
        # For checks that only need to succeed (the help of every module): capture the output and show it only on failure.
        # On a terminal ansible-doc would otherwise open a pager for each of the ~40 modules and wait for a key.
        result = subprocess.run(list(map(str, command)), cwd=cwd, env=env, text=True, capture_output=True, check=False)
        if result.returncode:
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            raise subprocess.CalledProcessError(result.returncode, command)

    with tempfile.TemporaryDirectory(prefix='hypercloud-check-') as temp:
        temp = Path(temp)
        collections = temp / 'collections'
        env = dict(os.environ, ANSIBLE_COLLECTIONS_PATH=str(collections),
                   PYTHONPATH=str(collections), ANSIBLE_LOCAL_TEMP=str(temp / 'ansible-tmp'))
        # Do not let a user's API credentials influence offline checks.
        env = {key: value for key, value in env.items() if not key.startswith('HYPERCLOUD_')}
        run([bin_dir / 'ansible-galaxy', 'collection', 'build', root, '--output-path', temp], env=env)
        artifact, = temp.glob('hypercloud-ansible-*.tar.gz')
        run([bin_dir / 'ansible-galaxy', 'collection', 'install', artifact, '-p', collections, '--offline'], env=env)
        installed = collections / 'ansible_collections/hypercloud/ansible'
        run([sys.executable, '-m', 'unittest', 'discover', '-s', installed / 'tests/unit', '-v'], cwd=temp, env=env)
        for plugin in sorted((installed / 'plugins/modules').glob('*.py')):
            name = plugin.stem
            run([bin_dir / 'ansible-doc', 'hypercloud.ansible.' + name], cwd=temp, env=env, quiet=True)
        run([bin_dir / 'ansible-doc', '-t', 'inventory', 'hypercloud.ansible.hypercloud'], cwd=temp, env=env, quiet=True)
        for example in sorted((root / 'examples').glob('*.yml')):
            run([bin_dir / 'ansible-playbook', '-i', 'localhost,', example, '--syntax-check'], env=env)
        for integration in sorted((root / 'tests/integration').glob('*.yml')):
            run([bin_dir / 'ansible-playbook', '-i', 'localhost,', integration, '--syntax-check'], env=env)
        run([sys.executable, root / 'tests/release.py'], cwd=temp, env=env)
        for runtime in ('runtime.py', 'runtime_phase4.py'):
            run([sys.executable, root / 'tests' / runtime], cwd=temp, env=env)
        if args.sanity:
            run([bin_dir / 'ansible-test', 'sanity', '--local', '--python',
                 f'{sys.version_info.major}.{sys.version_info.minor}', '--requirements'], cwd=installed, env=env)


if __name__ == '__main__':
    main()
