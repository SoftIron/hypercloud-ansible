"""Offline release guards and bundle-integrity checks; no network publication."""
import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('release_script', ROOT / 'scripts/release.py')
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


class ReleaseTests(unittest.TestCase):
    def test_tag_version_and_changelog_must_agree(self):
        self.assertEqual(release.validate_release({'version': '0.5.0'}, 'v0.5.0', {'releases': {'0.5.0': {}}}), '0.5.0')
        for version, tag, changes in (('0.5.0', 'v0.4.0', {'releases': {'0.5.0': {}}}),
                                      ('0.5.0', 'v0.5.0', {'releases': {}}), ('bad', 'vbad', {'releases': {}})):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                release.validate_release({'version': version}, tag, changes)

    def test_repository_metadata_rejects_credentials_and_non_https_urls(self):
        self.assertEqual(release.repository_url('https://github.com/example/repo.git'), 'https://github.com/example/repo')
        for url in ('http://github.com/example/repo', 'https://user:secret@github.com/example/repo',
                    'https://github.com/example/repo?token=secret', 'https://github.com/example'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                release.repository_url(url)

    def test_packaged_version_and_private_file_checks(self):
        metadata = dict(namespace='hypercloud', name='ansible', version='0.5.0', repository='https://github.com/example/repo',
                        homepage='https://github.com/example/repo', documentation='https://github.com/example/repo/docs',
                        issues='https://github.com/example/repo/issues')
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            (temp / 'MANIFEST.json').write_text(json.dumps({'collection_info': metadata}))
            (temp / 'test.txt').write_text('local log')
            for private in (False, True):
                archive_path = temp / 'bundle.tar.gz'
                with tarfile.open(archive_path, 'w:gz') as archive:
                    archive.add(temp / 'MANIFEST.json', arcname='MANIFEST.json')
                    if private:
                        archive.add(temp / 'test.txt', arcname='test.txt')
                if private:
                    with self.assertRaises(ValueError):
                        release.verify_archive(archive_path, metadata)
                else:
                    release.verify_archive(archive_path, metadata)
                    with self.assertRaises(ValueError):
                        release.verify_archive(archive_path, dict(metadata, version='0.4.0'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
