# Backup and recovery

## What a Saved snapshot protects

The job copies the entire personal SQLite database, including favorites, notes, tags, associations, stories, album order and pinned covers. An album stores references. The snapshot contains no original photographs, archive sites, catalog, login database, seed key, decryption keys or browser tray.

## Check the last transfer

1. Open `~/InstanceKeepsakes/recovery/` with Finder. Locate `saved-sync.json` and the named `saved-…sqlite3.age` file.
2. Compare the receipt’s bucket, archive and verification time with your expected destination. A timestamp ending in **Z** is UTC. Add eight hours for Manila.
3. Inspect `saved-sync.log` and `saved-sync-errors.log` privately. An unchanged run skips another upload. It does not recheck whether the previous object still exists.
4. Follow [DigitalOcean Spaces](digitalocean.md) to check the encrypted object. Keep an independent copy of the matching key. Record the last successful check and any gaps.

The sync utility verifies a new transfer by downloading it, comparing encrypted bytes and checking the recovered snapshot. This tests that transfer only. It does not exercise a complete replacement Mac.

## Recover a copy without replacing the live library

Use a trusted, private Mac with **age** installed, adequate disk space and a matching unprotected identity file. The following example requires replacing both paths. Run it from the Keepsakes checkout. Keep plaintext out of Git and shared folders.

```sh
.venv/bin/python saved_backup.py \
  --identity "/private/path/to/matching.agekey" \
  --recover "/private/path/to/saved-snapshot.sqlite3.age"
```

The default recovery destination is a fresh `restored-…` directory inside `~/InstanceKeepsakes/recovery/`. The recovered database is plaintext. Check the reported integrity result, then verify known albums and notes in an isolated library with the correct catalog.

**Stop before switching databases.** Preserve the existing database and SQLite sidecars together with writers stopped. A replacement can lose newer edits. Make a rollback plan and obtain approval before switching. Never point a rehearsal at the live catalog or its sync job.

For the complete collection, inventory evidence archives, media objects, catalog, indexes and authentication independently. Keep decryption material separately protected. A checksum calculated today cannot prove the original export checksum or source instance.

## New Photo Memories imports

Open **Photo Memories → Add Photos → Refresh status**. Keep the source files until each batch shows **Recovery verified**. Pending or failed batches stay on this Mac and retry when the desktop backup agent runs. It watches for new files and checks every five minutes while your Mac is awake and you are signed in. The separate worker needs the Photo Memories identity and bucket-scoped backup credentials even while the viewer is locked.

Each verified timestamp records one successful download, SHA-256 comparison and decryption check of every original, preview and thumbnail. It does not guarantee continued remote availability. Unchanged verified batches skip upload. If a retry persists, check the desktop agent, network, free space, local key and Spaces permissions. Never overwrite a conflicting object.

For recovery, download the private objects under `photo-memories/increments/v1/` to a separate owner-only directory. Preserve each opaque filename including the `.kphoto` extension. Use the matching Photo Memories identity and restrict file access to the owner. Compare SHA-256 with any surviving receipts in `~/InstanceKeepsakes/photo-sync/`. Verify each file with `photo_batches.inspect_batch(path, identity, path.stem, verify=True)` before placing it in an isolated restored library's `photo-increments/` directory. Unlock the restored library and check Recently Added. The original viewer and historical archive require separate recovery.

## Private on-demand viewing

After a verified upload, the Mac backup agent creates an encrypted catalog and thumbnails in `~/InstanceKeepsakes/photo-index/`. New imports use the local batch until this index is ready. Galleries and search can then work offline. Opening a preview fetches its encrypted byte range through the desktop service with the existing read-only Spaces key. Original files may contain GPS and remain outside the browser routes.

The service checks the requested range, authenticates the encrypted image and compares its SHA-256 with the encrypted catalog. It rechecks cached content on every read. The encrypted cache at `~/InstanceKeepsakes/photo-range-cache/` keeps up to 64 MiB of recently used image payloads. The limit excludes the catalogs, thumbnails, retained archives and the older historical media cache.

If Spaces is unreachable, the service can use a batch still in the active import folder. A failed integrity check blocks the affected image. Keep the full archives and recovery keys. The compact index and cache alone cannot recover the originals.


## Automatic local quarantine

On the Mac, the backup worker checks for an owner-only file at `~/InstanceKeepsakes/photo-sync/cleanup.conf`. Its single line is the activation time in ISO 8601 with a time zone. Only imports made after activation qualify. Rename it to `cleanup.conf.disabled` to pause future moves without stopping backups.

After upload verification, the worker independently downloads the encrypted batch using the reader. It checks the checksum, every recovered image, local encrypted thumbnails, catalog, byte ranges and a live preview request. This adds one full download and a small preview request per successful cleanup. Failures leave the batch active for retry.

Open **Add Photos → Refresh status**. **Local archive quarantined** means the encrypted batch moved to `~/InstanceKeepsakes/photo-quarantine/` with a checksum record. Quarantine still occupies disk space. Permanent removal requires a separate decision. The index, receipt and bounded cache stay active. Uncached images now require internet access.

To restore local fallback, pause cleanup, wait for the worker to finish, then move the matching encrypted batch back to `photo-increments/` under its original name without overwriting anything. Keep the index and receipt in place. The backup agent will recheck the restored file.
