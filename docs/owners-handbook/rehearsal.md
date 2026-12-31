# Rehearse a recovery

A rehearsal answers two questions. Can you rebuild a working library from the backups? Could you still do it without this Mac? Record the answers separately.

## 1. Gather the recovery material

- Locate the signed-in cloud account, independent access to its second factor and a read credential for each private bucket.
- Find the protected Saved identity and its passphrase. Locate the **encrypted recovery kit** containing the collection keys. These are separate files. The protected Saved identity alone cannot open all collections.
- Check the kit’s encryption method. A copy protected for email may require its own passphrase. Keep the kit and passphrases separately protected.
- Gather trusted checksums, the application revision, the private inventory and an offline guide. To retain the original sign-in, locate the matching built-in login database and seed key. A temporary test account cannot verify the original login.

## 2. Restore in isolation

Use a private, empty folder outside the checkout. Keep automatic uploads, desktop launchers and live catalog access disabled. Start with fresh downloads. Check every encrypted file against its receipt before using it.

1. Unlock the protected identity and recover the collection keys from the kit. Use the original media identities for the new vault and cache.
2. Restore a copy of the [Saved database](backups.md). Check integrity, row counts and its snapshot digest before making test changes.
3. Rebuild the viewer cache from the viewer support and stamp packages using the matching repository README. Keep the required marker. Verify the standalone archives separately, including collections outside the current catalog.
4. Start only the isolated viewer. Use a temporary owner and MFA enrollment if you are testing content recovery independently of account recovery.

## 3. Decide what passed

Check all collection homepages, records, thumbnails and originals. Try search, timelines, places, Rider previews and stamps. Verify known personal records first. In the disposable copy, save a note and an album, lock and unlock, then check both. Confirm that sign-out blocks private pages.

Record any dependency borrowed from the original Mac. Remove only disposable trial material when finished. Keep the originals until all required keys and records can be recovered independently and the results have been reviewed.
