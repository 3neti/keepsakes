"""Read-only, encrypted viewer cache. Only the offline builder needs recovery access."""
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from library_search import LibrarySearch


def cipher(keys, salt):
    from library_lock import MEDIA
    if set(keys) != set(MEDIA) or len(salt) != 32:
        raise ValueError("Incomplete cache credentials")
    material = b''.join(hashlib.sha256(keys[name].strip().encode()).digest() for name in sorted(MEDIA))
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt,
               info=b'keepsakes/viewer-cache/v1').derive(material)
    return Fernet(base64.urlsafe_b64encode(key))


def valid(name):
    path = PurePosixPath(name)
    return name not in ('', '.') and not path.is_absolute() and '..' not in path.parts and str(path) == name


def write_cache(destination, keys, entries):
    salt = os.urandom(32)
    box = cipher(keys, salt)
    index = {}
    with ZipFile(destination, 'x') as archive:
        archive.writestr('salt', salt)
        for name, data in entries:
            if not valid(name) or name in index:
                raise ValueError("Unsafe or duplicate viewer entry")
            number = str(len(index))
            archive.writestr(number, box.encrypt(data))
            index[name] = [number, len(data), hashlib.sha256(data).hexdigest()]
        archive.writestr('index', box.encrypt(json.dumps(index).encode()))
    return len(index)


class Viewer:
    def __init__(self, file, keys):
        if file.is_symlink() or file.stat().st_mode & 0o077:
            raise ValueError("Unsafe viewer cache permissions")
        self.search = LibrarySearch()
        self.archive = ZipFile(file)
        try:
            self.box = cipher(keys, self.archive.read('salt'))
            self.index = json.loads(self.box.decrypt(self.archive.read('index')))
            self.catalog = MemoryPath('/library/library.toml', viewer=self)
            if not self.catalog.is_file():
                raise ValueError("Missing viewer catalog")
        except Exception:
            self.close()
            raise

    def close(self):
        self.__dict__.pop("photo_review_key", None)
        self.catalog = MemoryPath('/library/library.toml', viewer=self)
        self.box = None
        self.archive.close()
        self.search.close()

    def read(self, name):
        if name not in self.index or self.box is None:
            raise FileNotFoundError(name)
        number, size, digest = self.index[name]
        try:
            data = self.box.decrypt(self.archive.read(number))
        except (InvalidToken, KeyError, BadZipFile, ValueError) as exc:
            raise OSError("Invalid viewer entry") from exc
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise OSError("Viewer entry does not match manifest")
        return data


class MemoryPath(PurePosixPath):
    """Only expose the path operations used by the read-only archive renderers."""
    def __init__(self, *parts, viewer):
        super().__init__(*parts)
        self.viewer = viewer

    def with_segments(self, *parts):
        return type(self)(*parts, viewer=self.viewer)

    def resolve(self):
        if '..' in self.parts or not self.is_relative_to('/library'):
            raise ValueError("Outside viewer")
        return self

    def key(self):
        return str(self.resolve().relative_to('/library'))

    def is_file(self):
        return self.key() in self.viewer.index

    exists = is_file

    def is_symlink(self):
        return False

    def stat(self):
        if not self.is_file():
            raise FileNotFoundError(self.name)
        return SimpleNamespace(st_size=self.viewer.index[self.key()][1], st_mtime_ns=getattr(self.viewer, 'revision', 0))

    def read_bytes(self):
        return self.viewer.read(self.key())

    def read_text(self, encoding='utf-8'):
        return self.read_bytes().decode(encoding)
