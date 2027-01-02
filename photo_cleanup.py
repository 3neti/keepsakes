"""Reversible cleanup of new Photo Memories imports after independent recovery."""
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile

from photo_batches import BUCKET, KINDS, PREFIX, cipher, inspect_batch, private, stamp
from photo_reader import directory, fetch, load
from saved_backup import digest
from saved_sync import spaces

POLICY = "cleanup.conf"
QUARANTINE = "photo-quarantine"


def verify_index(index, box, receipt, copy, catalog):
    """Compare the authenticated index and every range with the recovered archive."""
    record = load(index, box)
    if (record["catalog"] != catalog or record["size"] != copy.stat().st_size
            or record["sha256"] != receipt["sha256"]):
        raise ValueError("Index mismatch")
    with ZipFile(index) as compact, ZipFile(copy) as recovered, copy.open("rb") as source:
        for i in range(len(catalog["rows"])):
            for kind in KINDS:
                name = f"{i}/{kind}"
                start, length = record["ranges"][name]
                entry = recovered.getinfo(name)
                if length != entry.file_size:
                    raise ValueError("Incorrect range size")
                source.seek(start)
                blob = source.read(length)
                if blob != recovered.read(entry):
                    raise ValueError("Incorrect range")
                if kind == "thumb" and compact.read(name) != blob:
                    raise ValueError("Thumbnail mismatch")
                if i == 0 and kind == "preview":
                    if fetch(copy.stem, start, length, record["size"]) != blob:
                        raise ValueError("On-demand read failed")


def quarantine(root, path, identity, receipt, reader, verify_download, policy):
    state = root / "photo-sync"
    index = root / "photo-index" / (path.stem + ".kindex")
    private(index.parent)
    private(index)
    private(path)
    if (path.stat().st_nlink != 1 or receipt["key"] != PREFIX + path.name
            or receipt["bucket"] != BUCKET or receipt["state"] != "verified"
            or not receipt.get("verified") or receipt["file"] != stamp(path)
            or digest(path) != receipt["sha256"]):
        raise ValueError("Archive does not match its verified receipt")
    box = cipher(identity, path.stem)
    inputs = (index, policy, state / (path.stem + ".json"))
    saved = [stamp(p) for p in inputs]
    verify_download(path, identity, reader, BUCKET, state, receipt["file"][1], receipt["sha256"],
                    lambda copy, catalog: verify_index(index, box, receipt, copy, catalog))
    folder = directory(root, QUARANTINE)
    dest = folder / path.name
    fd = os.open(path.parent, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (os.path.lexists(dest) or stamp(path) != receipt["file"]
                or saved != [stamp(p) for p in inputs]):
            raise ValueError("Cleanup inputs changed")
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as out:
            json.dump(dict(sha256=receipt["sha256"], size=receipt["file"][1],
                           checked=datetime.now(timezone.utc).isoformat()), out)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name, dest.with_suffix(".json"))
        path.rename(dest)
    finally:
        os.close(fd)


def run(root, identity, status, verify_download):
    """Called under the sync lock. No cleanup unless explicitly enabled on this desktop."""
    policy = root / "photo-sync" / POLICY
    if not policy.exists():
        return 0, 0
    private(policy)
    since = datetime.fromisoformat(policy.read_text().strip())
    if since.tzinfo is None:
        raise ValueError("Expected timezone in cleanup policy")
    moved = failed = 0
    for path in (root / "photo-increments").glob("*.kphoto"):
        if not re.fullmatch("[0-9a-f]{32}", path.stem):
            continue
        try:
            info = status(root, path.stem)
            if info.get("state") != "verified" or info.get("bucket") != BUCKET:
                continue
            if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) < since:
                continue
            catalog = inspect_batch(path, identity, path.stem)
            if datetime.fromisoformat(catalog["added"]) < since:
                continue
            if os.path.lexists(root / QUARANTINE / path.name):
                raise FileExistsError("Already quarantined")
            credentials = Path.home() / ".config/instance-keepsakes/537-media-read"
            with closing(spaces(credentials, "sgp1")) as reader:
                quarantine(root, path, identity, info, reader, verify_download, policy)
            moved += 1
        except Exception as error:
            print("Archive retained for retry", type(error).__name__, flush=True)
            failed += 1
    return moved, failed
