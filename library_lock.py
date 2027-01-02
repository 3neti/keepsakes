"""Optional single-owner lock for the built-in Herd gateway."""
import asyncio
import base64
from collections import deque
import getpass
import json
import os
from pathlib import Path
import time
from zipfile import BadZipFile
from urllib.parse import parse_qs

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from jinja2 import Environment, FileSystemLoader

FORM = Environment(loader=FileSystemLoader(Path(__file__).parent / 'templates'),
                   autoescape=True).get_template('unlock.html')
MEDIA = {
    'photo-memories/media-library/paths.json': 'instance-keepsakes/photo-memories-20261226.agekey',
    'redemption-media/testing.json': 'x-change/database-backups/testing-database.agekey',
    'redemption-media/redeem.json': 'instance-keepsakes/redeem-x-20261226.agekey',
}
IDLE = 15 * 60


def cipher(phrase, salt):
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536)
    return Fernet(base64.urlsafe_b64encode(kdf.derive(phrase.encode())))


def seal(phrase, keys):
    salt = os.urandom(16)
    return salt + cipher(phrase, salt).encrypt(json.dumps(keys).encode())


def unseal(phrase, data):
    keys = json.loads(cipher(phrase, data[:16]).decrypt(data[16:]))
    if set(keys) != set(MEDIA):
        raise ValueError('Incomplete media key set')
    return keys


class LibraryLock:
    def __init__(self, path):
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError('Missing or unsafe library vault')
        self.data = path.read_bytes()
        self.viewer = None
        self.cache = path.with_name('viewer.cache')
        self.required = path.with_name('viewer.required')
        self.session = self.keys = self.timer = None
        self.attempts = deque()
        self.busy = asyncio.Lock()

    def clear(self):
        if self.timer:
            self.timer.cancel()
        if self.viewer:
            self.viewer.close()
            self.viewer = None
        self.timer = self.keys = self.session = None

    def active(self, session, touch=False):
        if self.keys is None or self.session != session:
            return False
        if time.time() >= self.deadline:
            self.clear()
            return False
        if touch:
            self.arm()
        return True

    def arm(self):
        if self.timer:
            self.timer.cancel()
        self.deadline = time.time() + IDLE
        self.timer = asyncio.get_running_loop().call_later(IDLE, self.clear)

    def page(self, message='', status=200):
        return HTMLResponse(FORM.render(message=message), status, headers={
            'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})

    async def unlock(self, request, session):
        if request.method == 'GET':
            return self.page()
        if request.method != 'POST' or request.headers.get('content-type','').split(';')[0] != 'application/x-www-form-urlencoded':
            return Response(status_code=405)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 8192:
                return Response(status_code=413)
        try:
            phrase = parse_qs(body.decode(), max_num_fields=1, errors='strict')['phrase'][0]
        except (KeyError, ValueError):
            return Response(status_code=400)
        async with self.busy:
            now = time.monotonic()
            while self.attempts and self.attempts[0] <= now - 300:
                self.attempts.popleft()
            if len(self.attempts) >= 5:
                return self.page('Too many attempts. Wait five minutes.', 429)
            self.attempts.append(now)
            try:
                keys = await asyncio.to_thread(unseal, phrase, self.data)
            except (InvalidToken, ValueError):
                return self.page('Could not unlock the library. Check the library passphrase.', 403)
            viewer = None
            if os.path.lexists(self.required) or os.path.lexists(self.cache):
                from viewer_cache import Viewer
                try:
                    viewer = await asyncio.to_thread(Viewer, self.cache, keys)
                except (OSError, ValueError, InvalidToken, BadZipFile, KeyError):
                    return self.page('Encrypted viewer unavailable. Check the viewer cache.', 503)
            self.clear()
            self.viewer = viewer
            self.attempts.clear()
            self.session, self.keys = session, keys
            self.arm()
            if viewer is not None:
                from photo_batches import PhotoBatches
                from photo_projection import refresh
                root = self.cache.parent.parent.parent
                if any(os.path.lexists(root / name) for name in ('photo-increments', 'photo-index')):
                    try:
                        store = PhotoBatches(root, self, session)
                        await asyncio.to_thread(refresh, store)
                    except (ValueError, OSError):
                        viewer.photo_error = True
            return RedirectResponse('/', 303)


def setup():
    import sys
    if not sys.stdin.isatty():
        raise SystemExit('Run this setup in a private Terminal.')
    root = Path.home() / 'InstanceKeepsakes'
    if not (root / 'recovery/library-recovery-check.log').is_file():
        raise SystemExit('Complete Verify-Library-Recovery.command first.')
    folder = root / 'identity/library-lock'
    if folder.exists():
        raise SystemExit('Library lock already provisioned. No changes made.')
    keys = {}
    for name, relative in MEDIA.items():
        path = Path.home() / '.config' / relative
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise SystemExit('Check media key permissions.')
        keys[name] = path.read_text()
    phrase = getpass.getpass('New library passphrase (at least 16 characters): ')
    if len(phrase.strip()) < 16 or len(phrase.encode()) > 1024:
        raise SystemExit('Choose a passphrase of 16 characters or more, up to 1024 bytes.')
    encrypted = seal(phrase, keys)
    try:
        verified = unseal(getpass.getpass('Repeat the library passphrase: '), encrypted)
    except InvalidToken:
        raise SystemExit('Passphrases did not match. No changes made.')
    if verified != keys:
        raise SystemExit('Verification failed.')
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        file = Path(tmp) / 'media.vault'
        file.write_bytes(encrypted)
        if unseal(phrase, file.read_bytes()) != keys:
            raise SystemExit('Vault readback failed.')
        folder.mkdir(mode=0o700)
        os.link(file, folder / 'media.vault')
    print('Vault verified. Restart the Keepsakes desktop service to switch gateways. Original keys retained.')


def decrypt_media(root, name, record, key):
    """Use only ciphertext on disk and pass the unlocked identity to age on stdin."""
    import hashlib
    import re
    import subprocess
    import tempfile
    from contextlib import closing

    if not re.fullmatch(r'[0-9a-f]{32}\.age', name):
        raise ValueError('Invalid object name')
    with tempfile.TemporaryDirectory() as work:
        file = root / 'cache' / name
        if not file.is_file():
            from saved_sync import spaces
            client = spaces(Path.home() / '.config/instance-keepsakes/537-media-read', 'sgp1')
            file = Path(work) / name
            with closing(client.get_object(Bucket='537-private-media', Key=name)['Body']) as stream:
                file.write_bytes(stream.read(record['encrypted'] + 1))
        if file.stat().st_size != record['encrypted']:
            raise ValueError('Unexpected encrypted size')
        data = subprocess.run(['age', '-d', '-i', '-', file], input=key, timeout=45,
                              capture_output=True, check=True).stdout
        if len(data) != record['size'] or hashlib.sha256(data).hexdigest() != record['sha']:
            raise ValueError('Unexpected media contents')
        return data, record['mime']


if __name__ == '__main__':
    os.umask(0o077)
    setup()
