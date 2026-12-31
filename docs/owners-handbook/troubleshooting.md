# Troubleshooting

## The website does not open

Confirm you are on the provisioned Mac. Open Herd and use the HTTPS address. If the browser warns about the certificate, check the local site mapping and certificate rather than bypassing the warning. A sign-in prompt is evidence that the site is reachable.

In Terminal check the two user services independently. These commands report state only.

```sh
launchctl print "gui/$(id -u)/local.keepsakes.desktop"
launchctl print "gui/$(id -u)/local.keepsakes.saved-sync"
```

If the installed desktop supervisor is stuck, finish edits and save your work first. Restarting interrupts open viewers.

```sh
launchctl kickstart -k "gui/$(id -u)/local.keepsakes.desktop"
```

Wait for the viewers to initialize. Read the local desktop error log if the failure continues. A missing job needs an installation review. The built-in login does not require starting the legacy Docker identity stack.

## Common symptoms

| Symptom | First check |
| --- | --- |
| Encrypted viewer unavailable | Preserve the vault and required marker. Check cache permissions and use the README rebuild steps with verified viewer and stamp packages. |
| 401, 403 or repeated sign-in | Return to the local HTTPS homepage. Check username, correct site, clock and MFA. See [credentials](credential-locations.md). |
| Missing images | Open the record directly. Check the local files, viewer service, network and media credentials. An unavailable preview may still have an original. |
| No matching results | Clear date, source and personalization filters. Try estimated dates or the original archive. |
| Saved seems empty | Verify the catalog and data directory before saving anything. Preserve the current database and review the [backup receipt](backups.md). |
| Album links no longer resolve | Check that the original collection identity, index and page paths were restored. |
| Tray does not persist | Stay in one tab, allow session storage and confirm you have not signed out. |
| Manual unavailable | Open the offline handbook or the repository’s Markdown. Rebuild with the instructions in README. |

If something still looks wrong, write down the time, action, approximate collection and error message. Remove personal content from any diagnostic screenshot.
