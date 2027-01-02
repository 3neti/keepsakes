"""Local Photo Memories increments. No upload endpoints or writes to the frozen viewer.

One immutable, independently recoverable encrypted file per accepted batch.
The caller supplies bounded image bytes, never browser paths or filesystem names.
Run blocking operations off the HTTP event loop. No plaintext staging or key files.
"""
import base64
from dataclasses import dataclass
from contextlib import contextmanager
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BUCKET = "537-private-keepsakes"
PREFIX = "photo-memories/increments/v1/"
PHOTO_KEY = "photo-memories/media-library/paths.json"
MANIFEST = "photo-memories/inventory/manifest.json"
MAX_IMAGE = 32 * 1024 * 1024
MAX_BATCH = 512 * 1024 * 1024
MAX_COUNT = 500
KINDS = ("original", "thumb", "preview")
FORMAT = b"keepsakes/photo-batch/v1"


PHOTO_CATEGORIES = frozenset({"photos", "screens", "chats", "signatures", "review"})


@dataclass(frozen=True, repr=False)
class Selection:
    data: bytes
    category: str
    reviewed_sha: str


def stamp(path):
    stat = path.stat()
    return [stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def render(data):
    """The native decoder checks type and dimensions, independently of any filename."""
    try:
        result = subprocess.run(
            ["/usr/bin/swift", Path(__file__).with_name("photo_preview.swift")],
            input=data, capture_output=True, timeout=30, check=True,
        )
        result = json.loads(result.stdout)
        return result["mime"], {k: base64.b64decode(result[k], validate=True)
                                for k in ("thumb", "preview")}
    except (subprocess.SubprocessError, KeyError, ValueError):
        raise ValueError("Unsupported or invalid picture") from None


def private(path):
    if (path.resolve() != path or path.stat().st_uid != os.getuid()
            or path.stat().st_mode & 0o077):
        raise PermissionError("Expected an owner-only local path")


def cipher(identity, batch):
    # Recovery copies may have different comments or line endings.
    lines = [line.strip() for line in identity.splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    if (len(lines) != 1 or not re.fullmatch(r"AGE-SECRET-KEY-(?:PQ-)?1[A-Z0-9]{58}", lines[0])
            or not re.fullmatch("[0-9a-f]{32}", batch)):
        raise ValueError("Invalid batch or missing identity")
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=bytes.fromhex(batch),
               info=FORMAT).derive(lines[0].encode())
    return AESGCM(key)


def put(archive, box, name, data):
    nonce = os.urandom(12)
    archive.writestr(ZipInfo(name), nonce + box.encrypt(nonce, data, name.encode()))


def get(archive, box, name):
    info = archive.getinfo(name)
    if info.compress_type != ZIP_STORED or not 28 <= info.file_size <= MAX_IMAGE + 28:
        raise ValueError("Invalid encrypted entry")
    blob = archive.read(info)
    return box.decrypt(blob[:12], blob[12:], name.encode())


def inspect_batch(path, identity, batch, *, verify=False):
    """Recovery check using only this file, its opaque ID and the Photo Memories identity."""
    private(path)
    box = cipher(identity, batch)
    with ZipFile(path) as archive:
        index = json.loads(get(archive, box, "catalog"))
        if index["version"] != 1 or index["id"] != batch or not 1 <= len(index["rows"]) <= MAX_COUNT:
            raise ValueError("Unexpected photo catalog")
        expected = ["catalog"]
        for number, row in enumerate(index["rows"]):
            for kind in KINDS:
                name = f"{number}/{kind}"
                expected.append(name)
                if verify and digest(get(archive, box, name)) != row["hashes"][kind]:
                    raise ValueError("Invalid photo content")
        if sorted(archive.namelist()) != sorted(expected):
            raise ValueError("Unexpected batch members")
        return index


class PhotoBatches:
    """Request-scoped access. A relock or another unlock invalidates existing handles."""

    @classmethod
    def for_request(cls, settings, request):
        """Use after built-in authentication and origin checks. Never reopen keys from disk."""
        from builtin_auth import COOKIE
        if not settings.herd or not settings.builtin:
            raise PermissionError("Local library required")
        login = settings.login
        vault = login.vault
        if (vault is None or not vault.keys or login.viewer_scope.get() is not vault.viewer
                or getattr(request.state, "media_keys", None) is not vault.keys):
            raise PermissionError("Unlock Photo Memories")
        return cls(settings.data, vault, login.session_hash(request.cookies[COOKIE]))

    def __init__(self, root, vault, session):
        self.root = Path(root).absolute()
        self.folder = self.root / "photo-increments"
        self.vault = vault
        self.session = session
        self.viewer = vault.viewer
        self._identity()
        private(self.root)

    def _identity(self):
        v = self.vault
        if (not self.session or not v.keys or self.viewer is None or v.viewer is not self.viewer
                or v.session != self.session or time.time() >= v.deadline):
            raise PermissionError("Unlock Photo Memories")
        return v.keys[PHOTO_KEY]

    @contextmanager
    def _writer(self):
        self._identity()
        private(self.root)
        self.folder.mkdir(mode=0o700, exist_ok=True)
        private(self.folder)
        fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def catalog(self):
        """Only encrypted, published batches participate in the read model."""
        self._identity()
        private(self.root)
        from photo_reader import load
        batches = []
        indexed = set()
        # A verified archive may move after its index is published. Snapshot archives first.
        archives = []
        if os.path.lexists(self.folder):
            private(self.folder)
            archives = list(self.folder.glob("*.kphoto"))
        folder = self.root / "photo-index"
        if os.path.lexists(folder):
            private(folder)
            for path in folder.glob("*.kindex"):
                record = load(path, cipher(self._identity(), path.stem))
                batches.append(record["catalog"])
                indexed.add(path.stem)
        for path in archives:
            if path.stem in indexed:
                continue
            try:
                batches.append(inspect_batch(path, self._identity(), path.stem))
            except FileNotFoundError:
                private(folder)
                compact = folder / (path.stem + ".kindex")
                batches.append(load(compact, cipher(self._identity(), path.stem))["catalog"])
        self._identity()
        return sorted(batches, key=lambda b: b["added"])

    def known(self):
        self._identity()
        known = {row["sha"] for row in json.loads(self.viewer.read(MANIFEST))}
        for previous in self.catalog():
            known.update(row["sha"] for row in previous["rows"])
        return known

    def review(self, data, kind):
        """Decode in memory only. No lock on the writer and no staging files."""
        self._identity()
        if kind not in ("thumb", "preview") or not 0 < len(data) <= MAX_IMAGE:
            raise ValueError("Invalid review request")
        sha = digest(data)
        exists = sha in self.known()
        _, images = render(data)
        self._identity()
        return dict(sha=sha, exists=exists, jpeg=base64.b64encode(images[kind]).decode())

    def read(self, batch, item, kind):
        if kind not in KINDS:
            raise ValueError("Unknown rendition")
        box = cipher(self._identity(), batch)
        private(self.root)
        path = self.folder / (batch + ".kphoto")
        compact = self.root / "photo-index" / (batch + ".kindex")
        if os.path.lexists(compact):
            from photo_reader import read
            private(compact.parent)
            try:
                return read(self, compact, item, kind)
            except ConnectionError:
                self._identity()
                if not path.exists():
                    raise
        private(self.folder)
        index = inspect_batch(path, self._identity(), batch)
        for number, row in enumerate(index["rows"]):
            if row["id"] == item:
                with ZipFile(path) as archive:
                    data = get(archive, box, f"{number}/{kind}")
                if digest(data) != row["hashes"][kind]:
                    raise ValueError("Invalid photo content")
                self._identity()
                return data
        raise FileNotFoundError("Unknown photo")

    def commit(self, label, pictures):
        """Consume a selection once. Failure publishes nothing. Retries skip exact matches."""
        writer = self.begin(label)
        try:
            next(writer)
            for data in pictures:
                if data is None:
                    raise ValueError("Invalid picture")
                writer.send(data)
            try:
                writer.send(None)
            except StopIteration as done:
                return done.value
        finally:
            writer.close()

    def begin(self, label):
        """Send pictures sequentially, None to publish, or close to discard."""
        if not isinstance(label, str) or not label.strip() or len(label) > 120 or not label.isprintable():
            raise ValueError("Invalid import label")
        with self._writer():
            known = self.known()
            ids = {sha[:12] for sha in known}
            batch = secrets.token_hex(16)
            box = cipher(self._identity(), batch)
            rows = []
            total = skipped = 0
            with tempfile.TemporaryDirectory(dir=self.folder) as work:
                path = Path(work) / "pending"
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
                    with ZipFile(out, "w") as archive:
                        count = 0
                        while True:
                            data = yield dict(processed=count, skipped=skipped)
                            self._identity()
                            if data is None:
                                break
                            count += 1
                            category, reviewed = "photos", None
                            if isinstance(data, Selection):
                                category, reviewed, data = data.category, data.reviewed_sha, data.data
                                if category not in PHOTO_CATEGORIES or not isinstance(reviewed, str):
                                    raise ValueError("Invalid selection")
                            if count > MAX_COUNT or not isinstance(data, bytes) or not 0 < len(data) <= MAX_IMAGE:
                                raise ValueError("Invalid picture or import limit exceeded")
                            total += len(data)
                            if total > MAX_BATCH:
                                raise ValueError("Batch too large")
                            sha = digest(data)
                            if reviewed is not None and reviewed != sha:
                                raise ValueError("Picture changed since review")
                            if sha in known:
                                del data
                                skipped += 1
                                continue
                            if sha[:12] in ids:
                                raise ValueError("Conflicting photo identifier")
                            mime, parts = render(data)
                            parts["original"] = data
                            self._identity()
                            for kind in KINDS:
                                put(archive, box, f"{len(rows)}/{kind}", parts[kind])
                            rows.append(dict(id=sha[:12], sha=sha, size=len(data), mime=mime,
                                             cat=category, day="Undated", basis="Undated",
                                             hashes={k: digest(parts[k]) for k in KINDS}))
                            ids.add(sha[:12])
                            known.add(sha)
                            del data, parts
                        if not rows:
                            return dict(batch=None, imported=0, skipped=skipped)
                        now = datetime.now(ZoneInfo("Asia/Manila"))
                        index = dict(version=1, id=batch, label=label.strip(), rows=rows,
                                     added=now.isoformat(), day=now.date().isoformat(),
                                     members=[digest(row["sha"].encode()) for row in rows])
                        put(archive, box, "catalog", json.dumps(index).encode())
                    out.flush()
                    os.fsync(out.fileno())
                inspect_batch(path, self._identity(), batch, verify=True)
                self._identity()
                # A hard link publishes atomically without overwriting another batch.
                os.link(path, self.folder / (batch + ".kphoto"))
            return dict(batch=batch, imported=len(rows), skipped=skipped, backup="pending")
