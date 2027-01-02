"""Compact, authenticated photo indexes and a private encrypted range cache."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import struct
import tempfile
import threading
from zipfile import ZipFile, ZipInfo

from cryptography.exceptions import InvalidTag

from photo_batches import BUCKET, KINDS, MAX_IMAGE, PREFIX, cipher, digest, get, private, put, stamp
from saved_backup import digest as file_digest
from saved_sync import spaces

LIMIT = 64 * 1024 * 1024
LOCK = threading.Lock()
INDEX = "range-index-v1"


def directory(root, name):
    folder = root / name
    folder.mkdir(mode=0o700, exist_ok=True)
    private(folder)
    return folder


def build(path, identity, receipt):
    """Called by the backup agent only after a complete verified round trip."""
    batch = path.stem
    box = cipher(identity, batch)
    private(path)
    if (receipt["state"] != "verified" or receipt["bucket"] != BUCKET
            or receipt["key"] != PREFIX + path.name or receipt["file"] != stamp(path)
            or file_digest(path) != receipt["sha256"]):
        raise ValueError("Unverified photo archive")
    folder = directory(path.parent.parent, "photo-index")
    dest = folder / (batch + ".kindex")
    with tempfile.TemporaryDirectory(dir=folder) as work:
        tmp = Path(work) / "building"
        with path.open("rb") as source, ZipFile(path) as archive, tmp.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            catalog = json.loads(get(archive, box, "catalog"))
            ranges = {}
            with ZipFile(out, "w") as compact:
                for i, row in enumerate(catalog["rows"]):
                    for kind in KINDS:
                        name = f"{i}/{kind}"
                        entry = archive.getinfo(name)
                        source.seek(entry.header_offset)
                        header = source.read(30)
                        start = source.tell() + sum(struct.unpack_from("<HH", header, 26))
                        ranges[name] = [start, entry.file_size]
                        if kind == "thumb":
                            if digest(get(archive, box, name)) != row["hashes"][kind]:
                                raise ValueError("Invalid thumbnail")
                            compact.writestr(ZipInfo(name), archive.read(entry))
                record = dict(catalog=catalog, ranges=ranges, size=receipt["file"][1],
                              sha256=receipt["sha256"])
                put(compact, box, INDEX, json.dumps(record).encode())
            out.flush()
            os.fsync(out.fileno())
        if stamp(path) != receipt["file"]:
            raise ValueError("Photo archive changed")
        os.replace(tmp, dest)


def load(path, box):
    private(path)
    with ZipFile(path) as archive:
        record = json.loads(get(archive, box, INDEX))
    if record["catalog"]["id"] != path.stem or record["catalog"]["version"] != 1:
        raise ValueError("Invalid compact catalog")
    return record


def fetch(batch, start, length, size):
    end = start + length - 1
    try:
        client = spaces(Path.home() / ".config/instance-keepsakes/537-media-read", "sgp1")
        with closing(client):
            response = client.get_object(Bucket=BUCKET, Key=PREFIX + batch + ".kphoto",
                                         Range=f"bytes={start}-{end}")
            with closing(response["Body"]) as stream:
                if (response["ResponseMetadata"]["HTTPStatusCode"] != 206
                        or response.get("ContentRange") != f"bytes {start}-{end}/{size}"
                        or response.get("ContentLength") != length):
                    raise ValueError("Unexpected photo range")
                return stream.read(length + 1)
    except (KeyError, ValueError):
        raise
    except Exception as exc:
        raise ConnectionError("Photo storage unavailable") from exc


def cache_write(path, blob):
    if len(blob) > LIMIT:
        return
    used = len(blob)
    entries = [p for p in path.parent.iterdir() if re.fullmatch(r"[0-9a-f]{64}\.part", p.name)]
    for entry in sorted(entries, key=lambda p: p.lstat().st_mtime_ns, reverse=True):
        private(entry)
        if used + entry.stat().st_size > LIMIT:
            entry.unlink()
        else:
            used += entry.stat().st_size
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        tmp = Path(work) / "writing"
        with tmp.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(blob)
        os.replace(tmp, path)


def read(store, path, item, kind):
    box = cipher(store._identity(), path.stem)
    record = load(path, box)
    for i, row in enumerate(record["catalog"]["rows"]):
        if row["id"] == item:
            break
    else:
        raise FileNotFoundError("Unknown picture")
    name = f"{i}/{kind}"
    start, length = record["ranges"][name]
    if not (28 <= length <= MAX_IMAGE + 28 and 0 <= start <= record["size"] - length):
        raise ValueError("Invalid range")

    def decode(blob):
        if len(blob) != length:
            raise ValueError("Truncated photo")
        data = box.decrypt(blob[:12], blob[12:], name.encode())
        if digest(data) != row["hashes"][kind]:
            raise ValueError("Invalid photo")
        store._identity()
        return data

    if kind == "thumb":
        with ZipFile(path) as archive:
            entry = archive.getinfo(name)
            if entry.compress_type or entry.file_size != length:
                raise ValueError("Invalid thumbnail entry")
            return decode(archive.read(entry))
    token = digest((record["sha256"] + "/" + name).encode())
    with LOCK:
        store._identity()
        cache = directory(store.root, "photo-range-cache") / (token + ".part")
        if cache.exists():
            private(cache)
            try:
                with cache.open("rb") as stream:
                    result = decode(stream.read(length + 1))
            except (InvalidTag, ValueError):
                cache.unlink()
            else:
                os.utime(cache, None)
                return result
    blob = fetch(path.stem, start, length, record["size"])
    data = decode(blob)
    with LOCK:
        store._identity()
        if not cache.exists():
            try:
                cache_write(cache, blob)
            except OSError:
                # A full disk must not prevent viewing an authenticated response.
                pass
    store._identity()
    return data
