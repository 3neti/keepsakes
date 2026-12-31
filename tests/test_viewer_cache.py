from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import InvalidToken

from library_lock import MEDIA
from viewer_cache import Viewer, write_cache


class ViewerCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = self.root / 'viewer.cache'
        self.keys = dict.fromkeys(MEDIA, 'synthetic')
        self.entries = [('library.toml', b'collection=[]'), ('site/private.html', b'confidential page')]
        write_cache(self.cache, self.keys, self.entries)
        self.cache.chmod(0o600)

    def test_encrypted_paths_content_and_lock(self):
        raw = self.cache.read_bytes()
        self.assertNotIn(b'confidential page', raw)
        self.assertNotIn(b'private.html', raw)
        view = Viewer(self.cache, self.keys)
        page = view.catalog.parent / 'site/private.html'
        self.assertEqual(page.read_text(), 'confidential page')
        self.assertEqual(page.stat().st_size, 17)
        with self.assertRaises(ValueError):
            (page.parent / '../outside').resolve()
        with self.assertRaises(ValueError):
            (page.parent / '/etc/passwd').resolve()
        view.close()
        self.assertIsNone(view.box)
        with self.assertRaises(FileNotFoundError):
            page.read_bytes()

    def test_no_fallback_and_wrong_keys(self):
        keys = self.keys.copy()
        keys[next(iter(keys))] = 'different'
        with self.assertRaises(InvalidToken):
            Viewer(self.cache, keys)
        view = Viewer(self.cache, self.keys)
        self.addCleanup(view.close)
        with self.assertRaises(FileNotFoundError):
            (view.catalog.parent / 'missing').read_bytes()
        with patch.object(view.archive, 'read', return_value=view.archive.read('0')):
            with self.assertRaises(OSError):
                (view.catalog.parent / 'site/private.html').read_bytes()

    def test_reject_unsafe_inputs_and_permissions(self):
        self.cache.chmod(0o644)
        with self.assertRaises(ValueError):
            Viewer(self.cache, self.keys)
        for i, name in enumerate(['../bad', '/bad', 'x/../y', 'library.toml']):
            with self.assertRaises(ValueError):
                write_cache(self.root / str(i), self.keys, self.entries + [(name, b'bad')])

    def test_build_from_cloud_download_and_reject_bad_checksum(self):
        import hashlib
        import io
        import json
        import shutil
        import subprocess
        import tarfile
        from build_viewer_cache import download, entries
        if not shutil.which('age') or not shutil.which('age-keygen'):
            self.skipTest('age required')
        identity = self.root / 'test.agekey'
        subprocess.run(['age-keygen', '-o', identity], check=True, stderr=subprocess.DEVNULL)
        recipient = subprocess.check_output(['age-keygen', '-y', identity]).decode().strip()
        raw = io.BytesIO()
        digests = {k: hashlib.sha256(v).hexdigest() for k, v in self.entries}
        with tarfile.open(fileobj=raw, mode='w:gz') as tar:
            for name, data in self.entries + [('SHA256.json', json.dumps(digests).encode())]:
                member = tarfile.TarInfo(name)
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
        payload = subprocess.check_output(['age', '-r', recipient], input=raw.getvalue())

        class Client:
            def get_object(self, **kwargs):
                return {'Body': self}

            def iter_chunks(self, size):
                yield payload

            def close(self):
                pass

        path = download(Client(), 'test', 'viewer', self.root / 'test.age')
        self.assertEqual(list(entries(path, hashlib.sha256(payload).hexdigest(), identity)), self.entries)
        with self.assertRaises(ValueError):
            list(entries(path, 'incorrect', identity))
