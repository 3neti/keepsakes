# DigitalOcean Spaces

## Find the private bucket

1. Open the [DigitalOcean dashboard](https://cloud.digitalocean.com/) in a trusted browser. This step requires internet access. Sign in to the team recorded in the private inventory.
2. Open **Spaces** and match the bucket name and region to `~/InstanceKeepsakes/handbook/private-inventory.yml`. If the list is empty, check the account and team before creating anything.
3. For Saved backups look under `saved/`. Match the encrypted filename to `~/InstanceKeepsakes/recovery/saved-sync.json`. A different collection may use a different layout. Record observations in the private backup inventory.
4. To review service access, open [Spaces Object Storage → Access Keys](https://docs.digitalocean.com/products/spaces/how-to/manage-access/) and match each key’s purpose, bucket scope and permissions to the private locator. Avoid displaying secret values. Keep the read credential separate from the credential used by the backup job.

## Know which access you need

| Task | Access |
| --- | --- |
| Check objects or billing | Account dashboard |
| Read encrypted remote media | Bucket-scoped media credential and the corresponding local decryption identity |
| Upload a Saved snapshot | Dedicated backup credential and the Saved identity |
| Recover a downloaded encrypted copy | Matching private identity, and its passphrase if protected |

The media viewer can use an encrypted cache. A cached picture opening does not establish that the remote object is still there. The manual and locally available pages can work offline. Uncached remote-only media needs connectivity. Keep objects private. Do not enable public CDN links to troubleshoot a missing picture.

## When replacing a key

Keep a working copy available during a planned rotation. Issue a replacement scoped to the intended bucket and task. Update the appropriate private credential file with restricted permissions. Test a read or a scheduled backup and its receipt before retiring the old key. If a key has leaked, revoke it promptly and investigate access.

For costs check the account’s current billing and usage. Before cancelling storage, inventory every collection and obtain independent readable copies plus their keys. A Git clone, an object count or one successful transfer cannot establish completeness.
