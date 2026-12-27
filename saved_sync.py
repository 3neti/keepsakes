"""One pass of private, append-only Saved page backup for macOS."""
import argparse
import fcntl
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from saved_backup import backup, digest, recover


def spaces(credentials, region):
    import boto3
    from botocore.config import Config

    if credentials.is_symlink() or credentials.stat().st_mode & 0o077:
        raise PermissionError("Expected private Spaces credentials")
    access, secret = credentials.read_text().splitlines()
    if not re.fullmatch("[a-z]{3}[0-9]", region) or not access or not secret:
        raise ValueError("Invalid Spaces settings")
    return boto3.client(
        "s3", endpoint_url=f"https://{region}.digitaloceanspaces.com",
        region_name=region, aws_access_key_id=access, aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"},
                      request_checksum_calculation="when_required",
                      response_checksum_validation="when_required", connect_timeout=10,
                      read_timeout=45, retries={"max_attempts": 2}),
    )


def transfer(client, bucket, archive, identity):
    encrypted = archive.read_bytes()
    if not encrypted.startswith(b"age-encryption.org/v1"):
        raise ValueError("Expected ciphertext")
    location = dict(Bucket=bucket, Key="saved/" + archive.name)
    try:
        client.put_object(**location, Body=encrypted, ACL="private",
                          ContentType="application/octet-stream", IfNoneMatch="*")
    except Exception as exc:
        if getattr(exc, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
            raise
    stream = client.get_object(**location)["Body"]
    try:
        data = stream.read(len(encrypted) + 1)
    finally:
        stream.close()
    if data != encrypted:
        raise ValueError("Remote ciphertext mismatch")
    with tempfile.TemporaryDirectory(dir=archive.parent) as folder:
        downloaded = Path(folder) / "download.age"
        downloaded.write_bytes(data)
        restored, count = recover(downloaded, identity, Path(folder) / "check")
        return digest(restored), count


def sync(root, identity, client, bucket):
    directory = root / "recovery"
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / ".saved.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        receipt = directory / "saved-sync.json"
        last = json.loads(receipt.read_text()) if receipt.exists() else {}
        previous = last.get("snapshot") if last.get("bucket") == bucket else None
        pending = directory / "saved-pending.json"
        if pending.exists():
            job = json.loads(pending.read_text())
            if job["bucket"] != bucket or not re.fullmatch(
                    r"saved-[0-9]{8}T[0-9]{12}Z[.]sqlite3[.]age", job["archive"]):
                raise ValueError("Check pending backup destination")
            archive = directory / job["archive"]
            if archive.is_symlink() or digest(archive) != job["sha256"]:
                raise ValueError("Pending archive changed")
        else:
            archive, _ = backup(root, identity, unchanged=lambda value: value == previous)
            if archive is None:
                return "unchanged"
            with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as out:
                json.dump(dict(bucket=bucket, archive=archive.name, sha256=digest(archive)), out)
            os.replace(out.name, pending)
        snapshot, _ = transfer(client, bucket, archive, identity)
        with tempfile.NamedTemporaryFile(mode="w", dir=directory, delete=False) as out:
            json.dump(dict(bucket=bucket, archive=archive.name, sha256=digest(archive),
                           snapshot=snapshot, verified=datetime.now(timezone.utc).isoformat()), out)
        os.replace(out.name, receipt)
        pending.unlink()
        return "verified"


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.home() / "InstanceKeepsakes")
    parser.add_argument("--identity", type=Path, required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--bucket", required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    if root.is_relative_to(Path(__file__).resolve().parent):
        parser.error("Private library required outside the application.")
    try:
        client = spaces(args.credentials, args.region)
        print(datetime.now(timezone.utc).isoformat(), sync(root, args.identity, client, args.bucket))
    except Exception as error:
        raise SystemExit(f"Saved backup failed ({type(error).__name__})") from None
