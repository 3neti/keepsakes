"""One private, retryable Photo Memories backup pass for a separate desktop agent."""
import argparse
import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import tempfile

from photo_batches import BUCKET, PREFIX, cipher, inspect_batch, private, stamp
from photo_reader import build, load
from saved_backup import digest
from saved_sync import spaces


def status(root, batch, *, identity=None):
    """Match the last recovery check to the local archive or its authenticated index."""
    try:
        if not re.fullmatch("[0-9a-f]{32}", batch):
            return {}
        path = root / "photo-increments" / (batch + ".kphoto")
        receipt = root / "photo-sync" / (batch + ".json")
        private(receipt.parent)
        private(receipt)
        info = json.loads(receipt.read_text())
        if identity is not None and not os.path.lexists(path):
            compact = root / "photo-index" / (batch + ".kindex")
            private(compact.parent)
            record = load(compact, cipher(identity, batch))
            if (info["state"] == "verified" and info["bucket"] == BUCKET
                    and info["key"] == PREFIX + path.name and info.get("verified")
                    and info["sha256"] == record["sha256"] and info["file"][1] == record["size"]):
                return info
            return {}
        if (info["file"] == stamp(path) and info["key"] == PREFIX + path.name
                and info["state"] in ("verified", "retry")):
            return info
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        pass
    return {}


def transfer(path, identity, client, bucket, scratch):
    inspect_batch(path, identity, path.stem, verify=True)
    sha = digest(path)
    size = path.stat().st_size
    location = dict(Bucket=bucket, Key=PREFIX + path.name)
    try:
        with path.open("rb") as source:
            client.put_object(**location, Body=source, ACL="private", IfNoneMatch="*",
                              ContentType="application/octet-stream", ContentLength=size)
    except Exception as error:
        if getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
            raise
    verify_download(path, identity, client, bucket, scratch, size, sha)
    return sha


def verify_download(path, identity, client, bucket, scratch, size, sha, check=None):
    location = dict(Bucket=bucket, Key=PREFIX + path.name)
    with tempfile.TemporaryDirectory(dir=scratch) as folder:
        copy = Path(folder) / path.name
        stream = client.get_object(**location)["Body"]
        try:
            with copy.open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                remaining = size
                while chunk := stream.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError("Oversize encrypted backup")
                    out.write(chunk)
        finally:
            stream.close()
        if remaining or digest(copy) != sha:
            raise ValueError("Remote ciphertext mismatch")
        catalog = inspect_batch(copy, identity, copy.stem, verify=True)
        if check:
            check(copy, catalog)


def sync(root, identity, client, bucket):
    private(root)
    folder = root / "photo-increments"
    private(folder)
    state = root / "photo-sync"
    state.mkdir(mode=0o700, exist_ok=True)
    private(state)
    verified = failed = 0
    with (state / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for path in sorted(folder.glob("*.kphoto")):
            if not re.fullmatch("[0-9a-f]{32}", path.stem):
                failed += 1
                continue
            previous = status(root, path.stem)
            if previous.get("state") == "verified" and previous.get("bucket") == bucket:
                if bucket == BUCKET and not (root / "photo-index" / (path.stem + ".kindex")).exists():
                    try:
                        build(path, identity, previous)
                    except Exception:
                        failed += 1
                continue
            try:
                private(path)
                info = dict(file=stamp(path), key=PREFIX + path.name, bucket=bucket, state="retry")
            except OSError:
                failed += 1
                continue
            try:
                sha = transfer(path, identity, client, bucket, state)
                if stamp(path) != info["file"]:
                    raise ValueError("Batch changed")
            except Exception:
                failed += 1
            else:
                verified += 1
                info.update(state="verified", sha256=sha, verified=datetime.now(timezone.utc).isoformat())
            with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as out:
                json.dump(info, out)
                out.flush()
                os.fsync(out.fileno())
            os.replace(out.name, state / (path.stem + ".json"))
            if bucket == BUCKET and info["state"] == "verified":
                try:
                    build(path, identity, info)
                except Exception:
                    failed += 1
        if bucket == BUCKET:
            from photo_cleanup import run
            moved, deferred = run(root, identity, status, verify_download)
            if moved:
                print("Verified archives quarantined", moved, flush=True)
            failed += deferred
    return verified, failed


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--region", required=True)
    args = parser.parse_args()
    try:
        private(args.identity)
        done, errors = sync(args.root, args.identity.read_text(),
                            spaces(args.credentials, args.region), args.bucket)
    except Exception as error:
        raise SystemExit("Photo backup unavailable · " + type(error).__name__) from None
    if done or errors:
        print(datetime.now(timezone.utc).isoformat(), "verified", done, "retry", errors)
    raise SystemExit(int(bool(errors)))
