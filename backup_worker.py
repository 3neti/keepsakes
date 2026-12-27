"""Optional backup-only process. Never give write credentials to the web container."""
import os
from pathlib import Path
import time

from saved_sync import spaces, sync
from settings import BASE, environment


def main():
    os.umask(0o077)
    env = environment()
    if env.get("BACKUP_ENABLED") != "true":
        raise SystemExit("Set BACKUP_ENABLED=true for the dedicated worker")
    interval = int(env.get("BACKUP_INTERVAL_MINUTES", "60"))
    root = Path(env["KEEPSAKES_DATA_DIR"]).expanduser().resolve()
    if interval < 1 or root.is_relative_to(BASE) or not root.is_dir():
        raise SystemExit("Invalid backup directory or interval")
    identity = Path(env["BACKUP_IDENTITY_FILE"])
    client = spaces(Path(env["BACKUP_CREDENTIALS_FILE"]), env["BACKUP_REGION"])
    while True:
        try:
            if (root / "personal.sqlite3").is_file():
                print("Backup", sync(root, identity, client, env["BACKUP_BUCKET"]), flush=True)
        except Exception as error:
            print("Backup failed", type(error).__name__, flush=True)
        time.sleep(interval * 60)


if __name__ == "__main__":
    main()
