"""Make and recover standalone age-encrypted snapshots of Saved pages."""
import argparse
import hashlib
import os
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def inspect(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite integrity check failed")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("SELECT collection,path,title,favorite,note,tags,version FROM saved LIMIT 0")
        return db.execute("SELECT count(*) FROM saved").fetchone()[0]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def recover(archive, identity, destination):
    """Decrypt into a new private directory, never over the active database."""
    destination.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=destination) as folder:
            restored = Path(folder) / "personal.sqlite3"
            subprocess.run(["age", "-d", "-i", identity, "-o", restored, archive], check=True)
            restored.chmod(0o600)
            count = inspect(restored)
            result = destination / restored.name
            os.link(restored, result)
            return result, count
    except Exception:
        destination.rmdir()
        raise


def backup(root, identity, *, unchanged=None):
    root = root.resolve()
    recovery = root / "recovery"
    recovery.mkdir(mode=0o700, exist_ok=True)
    recipient = subprocess.check_output(["age-keygen", "-y", identity]).decode().strip()
    source = root / "personal.sqlite3"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = recovery / f"saved-{stamp}.sqlite3.age"
    with tempfile.TemporaryDirectory(dir=recovery) as folder:
        work = Path(folder)
        snapshot = work / "snapshot.sqlite3"
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as live:
            with closing(sqlite3.connect(snapshot)) as target:
                live.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
        count = inspect(snapshot)
        if unchanged and unchanged(digest(snapshot)):
            return None, count
        encrypted = work / "snapshot.age"
        subprocess.run(["age", "-r", recipient, "-o", encrypted, snapshot], check=True)
        encrypted.chmod(0o600)
        restored, recovered = recover(encrypted, identity, work / "check")
        if recovered != count or digest(snapshot) != digest(restored):
            raise ValueError("Recovered snapshot did not match")
        os.link(encrypted, archive)
    return archive, count


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.home() / "InstanceKeepsakes")
    parser.add_argument("--recover", type=Path, help="Archive to recover into a new folder")
    args = parser.parse_args()
    root = args.root.resolve()
    if root.is_relative_to(Path(__file__).resolve().parent):
        parser.error("Use a private library directory outside the application.")
    if args.recover:
        destination = root / "recovery" / ("restored-" + datetime.now().strftime("%Y%m%d-%H%M%S%f"))
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        path, count = recover(args.recover.resolve(), args.identity, destination)
    else:
        path, count = backup(root, args.identity)
    print(f"Verified {count} saved pages in {path}")
    print("SHA-256", digest(path))
