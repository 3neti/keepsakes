import asyncio
import hashlib
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import InvalidToken
from library_lock import LibraryLock, MEDIA, decrypt_media, seal, unseal


class LockTests(unittest.IsolatedAsyncioTestCase):
    async def test_expiry_and_session_isolation(self):
        phrase = secrets.token_urlsafe(24)
        keys = dict.fromkeys(MEDIA, 'synthetic')
        data = seal(phrase, keys)
        self.assertNotIn(b'synthetic', data)
        self.assertEqual(unseal(phrase, data), keys)
        with self.assertRaises(InvalidToken):
            unseal('incorrect', data)
        with self.assertRaises(InvalidToken):
            unseal(phrase, data[:-10])
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / 'vault'
            file.write_bytes(data)
            file.chmod(0o644)
            with self.assertRaises(ValueError):
                LibraryLock(file)
            file.chmod(0o600)
            lock = LibraryLock(file)
            lock.keys, lock.session = keys, 'a'
            with patch('library_lock.IDLE', .05):
                lock.arm()
                self.assertFalse(lock.active('b'))
                self.assertTrue(lock.active('a'))
                await asyncio.sleep(.1)
            self.assertIsNone(lock.keys)
            self.assertFalse(lock.active('a'))

    @unittest.skipUnless(shutil.which('age') and shutil.which('age-keygen'), 'age required')
    async def test_read_with_only_session_identity(self):
        key = subprocess.check_output(['age-keygen'], stderr=subprocess.DEVNULL)
        public = subprocess.check_output(['age-keygen', '-y'], input=key).decode().strip()
        data = b'example'
        encrypted = subprocess.check_output(['age', '-r', public], input=data)
        item = dict(sha=hashlib.sha256(data).hexdigest(), size=len(data), encrypted=len(encrypted), mime='image/png')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'cache').mkdir()
            name = 'a'*32 + '.age'
            (root/'cache'/name).write_bytes(encrypted)
            self.assertEqual(decrypt_media(root, name, item, key), (data, 'image/png'))
            with self.assertRaises(ValueError):
                decrypt_media(root, name, dict(item, sha='wrong'), key)
