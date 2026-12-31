# My Keepsakes

A private FastAPI homepage for trusted MkDocs viewers. In local mode it runs on the Mac.
It searches local MkDocs indexes, checks viewer availability and
relays read-only pages and media through one loopback address.

## Optional library lock on the provisioned Mac

Use the built-in Herd login with MFA enabled. Before enrollment, verify the protected
Saved identity against the recovery kit and the working keys using the private
`Verify-Library-Recovery.command` in the recovery folder. Keep independent recovery
material. Run `Setup-Library-Lock.command` in Terminal. Record the new passphrase
separately. Restart the desktop supervisor after enrollment and confirm the old
loopback servers have stopped. Open Keepsakes through Herd.

The protected gateway unlocks a single session. Opening another session with the
passphrase replaces the previous unlock. Sign-out, **Lock library**, a service
restart or 15 minutes without protected requests drops the in-process key reference.
Status polling does not renew it. Existing downloads and in-flight responses
cannot be recalled. The gateway uses the encrypted cache or scoped read access
to Spaces. Only the three active media identities go in the vault.

This is a transition step. The original local identities, other service credentials,
local pages, personal database and indexes remain on disk. A user with filesystem
access can still read them. Preserve all recovery material until an isolated restore
and migration are complete. Do not remove the lock folder to reset a passphrase.

## Read or rebuild the manual

Start with the [field guide](docs/index.md), [credentials guide](docs/owners-handbook/credential-locations.md)
or [one-page emergency instructions](docs/emergency/index.md). On the desktop choose
**Help** or open [the local manual](https://keepsakes.test/manual/).

The Markdown in `docs/` is authoritative. Use the existing docs-tooling environment
with MkDocs 1.6 and Material, and WeasyPrint on PATH. Run from this checkout.

```sh
../packages/docs-tooling/.venv/bin/python build_manual.py
```

The strict build uses native Material with local assets, no remote fonts or plugin scripts.
It externalizes inline scripts for the viewer's content security policy, then builds
`~/InstanceKeepsakes/handbook/site/`, a standalone `START-HERE.html`, the combined
`Field-Guide.pdf`, separate user and owner PDFs and a one-page `START-HERE.pdf`.
With built-in login, choose **Help & User Manual** before signing in. Anyone who
can reach this viewer can read the generated `site/` directory including the PDF.
Keep its contents suitable for public access. External authentication gateways
retain their own access controls.
For other data roots provision that directory at `KEEPSAKES_DATA_DIR/handbook/site/`.
Keep all other handbook files outside it. The application has no runtime MkDocs dependency.

Copy [the blank inventory](private-inventory.example.yml) to the private handbook folder
only if one does not exist. Fill in locations and verification dates there, never secrets.
Store the recovery locator independently of the Mac.

For each feature update the relevant chapters, update operations guidance when needed,
run the build and check links, PDF page breaks and offline use. Regenerate illustrations
with `node tests/albums.cjs --manual` using Playwright and its Chromium browser on the
module path. It uses a disposable catalog and bundled sample art. Review images before
staging them. No private catalogs, real screenshots, generated editions or local keys in Git.

## Run locally

Use Python 3.11 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python launch.py
```

The launcher starts configured viewers and opens http://127.0.0.1:8780/.
Pass `--no-browser` to skip opening a tab. Running services are reused.
Keep the launcher running. Ctrl+C stops only the services that it started.
To run the homepage alone, use `.venv/bin/python app.py`.

Press / to search, filter by collection and press Escape to clear. Results
are grouped by page. Search uses SQLite FTS5 in memory, with prefix matching
for up to twelve terms. Only indexed text is searchable. There is no OCR.
The browser sends searches in a local POST body. The app does not save queries.
A missing index is reported and other collections remain searchable.

## Private catalog

Create `~/InstanceKeepsakes/library.toml` outside the repository, or set
`KEEPSAKES_CATALOG` to another private TOML file. Repeat this section for
each local viewer.

```toml
[[collection]]
title = "Field notes"
label = "Notebook"
description = "Sketches and journals from the coast."
port = 9101
index = "notes/media.json"
prefix = "/originals/"
links = { Sketches = "sketches", Journal = "journal" }
search = "notes/site/search/search_index.json"
gateway = "notes/gateway.py"
python = "tools/.venv/bin/python"
args = []
```

The optional search path points to a generated MkDocs JSON index. Changes
are picked up on the next query. For managed startup, specify the local
gateway script, interpreter and optional mode names relative to the catalog
directory. These are trusted programs. Protect the catalog and scripts with
owner-only permissions. Omit gateway, python and args for independently
managed viewers. Only configure ports reserved for your own local viewers.

The optional prefix selects paths in a JSON object mapping media paths to
string identifiers. The homepage counts distinct identifiers. Index paths
are relative to the catalog folder. An unavailable index displays a dash.

### Collection presentation

Add one inline `presentation` table inside each `[[collection]]` in your private
catalog. Choose one of these examples per collection.

```toml
presentation = { layout = "album", density = "compact", navigation = "sections" }
```

```toml
presentation = { layout = "journal", widgets = ["lightbox", "saved", "evidence", "amounts", "sorting"], navigation = "sections" }
```

```toml
presentation = { layout = "standard", widgets = [], navigation = "native" }
```

| Layout | Behavior | Default widgets |
|---|---|---|
| standard | Retain the original page layout | lightbox, saved |
| album | Justified rows for one photo-only grid. Density starts at album or compact | lightbox, saved |
| journal | Enhance matching evidence cards and financial tables | lightbox, saved, evidence, amounts, sorting |
| auto | Detect both supported formats for older catalogs | All five |

Omitting presentation selects auto and native navigation. Explicit widgets
replace the default list. The album layout works independently of lightbox.
The saved widget groups Favorites, notes, tags and the Saved shortcut.
Hiding it leaves annotations and the library Saved page intact. These options
govern presentation only. Keep access controls and sensitive data policies
separate. Home and authenticated sign-out remain available.

Choose sections to add a toolbar menu from the existing links table in its
configured order. Each value is a single local section slug. The homepage
uses these same links. Native navigation keeps the original MkDocs sidebar
without adding a menu. Reload a page to pick up presentation edits. Invalid
settings or duplicate ports cause the catalog to be rejected. Restore the
previous file if a change prevents loading.

New collections can reuse existing widgets with compatible markup. The
album expects a single .album with a.tile.photos children. The lightbox
recognizes the supported item, preview and figure links. Journal enhancements
use the published column labels and evidence markup. A different source
schema may need an adapter. Configuration never imports custom scripts.

## Local boundaries

Use only trusted local viewers with relative links. They share the same web
origin through the relay. Root-relative links, redirects and POST-based features
require separate integration. The viewers continue to handle media decryption and caching.
Search does not include fields deliberately omitted from the source indexes. No login is provided.
Anyone with access to the local machine may be able to read the collections.
Keep private files, credentials and generated sites outside this checkout.
Never expose this service through a public tunnel.

Run tests with `.venv/bin/python -m unittest discover -s tests`.

## Saved pages backup

Install age and age-keygen on your PATH for backups and the recovery tests.
Keep a separate protected copy of your age identity. Losing it makes these
snapshots inaccessible. The default library directory is ~/InstanceKeepsakes.

Run after changing favorites, notes or tags. Each manual run creates a new
encrypted companion file under recovery/ and tests decryption, SQLite integrity
and byte equality before publishing the file locally.

```sh
python3 saved_backup.py --identity /path/to/recovery.agekey
python3 saved_backup.py --identity /path/to/recovery.agekey --recover /path/to/snapshot.sqlite3.age
```

Recovery leaves a verified plaintext personal.sqlite3 inside a new owner-only
folder under recovery/. It never replaces live edits. To use a recovered copy,
stop the library, preserve the current database and any SQLite sidecars together
elsewhere, place the recovered database beside library.toml and restart.
Keep the original collection index paths and page URLs for saved links.
Snapshots contain only the database. Store encrypted copies separately from
the identity. No automatic upload, schedule or deletion is configured.

## Scheduled encrypted copies

Use a separate Python environment with boto3 (tested with 1.45.8), age and
age-keygen. Supply an owner-only credentials file containing a bucket-limited
Spaces key ID and secret on separate lines. Protect the recovery identity
independently and test its recovery away from the live database.

```sh
python3 saved_sync.py --identity /private/recovery.agekey \
  --credentials /private/spaces --region REGION --bucket BUCKET
```

Run at login and hourly using a user LaunchAgent with absolute executable
and file paths and a PATH containing age. Check the first run before scheduling.
The job snapshots the live database and skips unchanged snapshots after a
verified transfer. Only encrypted database snapshots are uploaded under saved/.
A private conditional PUT is followed by download, byte comparison, decryption
and SQLite verification. Failed checks leave a pending job for the next run.
After an interrupted transfer, newer edits are captured on the run after retry.
The latest receipt is recovery/saved-sync.json. Keep the local recovery directory
private. No automatic pruning or remote deletion occurs. Unchanged runs do
not audit continued remote availability. Download the encrypted object and
use saved_backup.py --recover to restore a separate copy.

## Environment and container commissioning

Copy .env.example to .env for development. Process variables override the
file, without interpolation. Restart after changes. Local mode stays on
127.0.0.1 and uses launch.py. APP_PORT changes the homepage alone. Keep the
local backup job pointed at the same KEEPSAKES_DATA_DIR as personal.sqlite3.
The database filename is fixed. SQLite requires one writable persistent
filesystem and one web replica. All allowed users share all data and edits.

Cloud mode uses app.py directly. Build with `docker build -t keepsakes:local .`.
Supply environment settings at runtime. Never copy a local .env wholesale.
Mount the published collections read-only, data read-write for UID 10001
and only necessary secrets as read-only files. Do not mount your home directory.

```sh
docker run --rm --read-only --tmpfs /tmp --env-file /private/web.env \
  -v /private/collections:/collections:ro -v /private/data:/data \
  -v /private/web-secrets:/run/secrets:ro \
  -p 127.0.0.1:8080:8080 keepsakes:local
```

Use the cloud variables from .env.example in web.env with literal values
without shell quotes. Set KEEPSAKES_MODE=cloud explicitly. Configure an HTTPS
reverse proxy to handle browser sign-in, preserve the public Host, strip
incoming Authorization and inject a short-lived RS256 JWT as a Bearer token
on every request, including assets. Keep the backend private. Configure a
dedicated issuer and audience for this library and mount its RSA public PEM.
The token must contain iss, aud, sub, iat, exp, email and boolean email_verified
equal to true. Only listed addresses are accepted. Rotate the pinned PEM and
restart on issuer key rotation. There is no built-in login callback or JWKS
discovery. Disable proxy caching and sensitive request logging.

Use the same catalog layout with KEEPSAKES_CATALOG=/collections/library.toml.
Cloud mode ignores local launcher fields. Keep the original index path for
Saved links. The port is a unique collection ID. Search must point to the
published site under a dedicated directory ending in /search/search_index.json.
Only trusted published content belongs under that site. All its files are
accessible to authorized users. Use an empty JSON object as the media mapping
for a text-only site. For encrypted media add these fields to each collection.

```toml
manifest = "notes/index.json"
key_file = "notes.agekey"
objects = "notes/objects"
```

Map URL paths beginning with / to 32 lowercase hexadecimal IDs. The manifest
maps IDs to encrypted byte length (encrypted), plaintext SHA-256 (sha) and
mime. The identity filename is relative to MEDIA_KEYS_DIR. Local storage reads
ID.age from objects. Spaces reads the same name from the bucket root using a
read-only credential file containing ID and secret on separate lines, mode
0600 or 0400. Cache size zero disables on-disk caching. Only ciphertext is
cached. The server can access plaintext, including thumbnails and search
indexes. Review the trust boundary before using real data.

For scheduled backups run a separate instance of the image with command
`python backup_worker.py`, the same writable /data volume, and a separate
environment with BACKUP_ENABLED=true and the BACKUP_* settings shown in the
example. Supply only its dedicated recovery identity and backup credentials.
Never give those to the web process. Keep an independent protected key copy.
Use separate backup buckets for different installations.

Run tests with requirements-cloud.txt and age installed using
`python -m unittest discover -s tests` in a clean development environment.

## Browser session rehearsal

Cloud pages expect the authentication gateway to handle same-origin
`POST /auth/logout`, check the request origin and invalidate the session
server-side. Return 204 or redirect to the login page. Forward authenticated
`GET /auth/check` to the app (204). After logout, that check must return
401, 403 or a login redirect. Avoid silent re-login after explicit sign-out.
The sign-out button checks revocation before leaving the page. Background
tabs check the session when visible again. A page already visible to the
user is not continuously checked for expiry.

For a local exercise, build the image as above and run from the repository:

```sh
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  -p 127.0.0.1:8791:8791 \
  -v "$PWD/tests/rehearsal.py:/app/rehearsal.py:ro" \
  keepsakes:local python rehearsal.py
```

Open http://127.0.0.1:8791/ and try the guest, then the owner. Favorite the
notebook, sign out from Saved and use Back. Sign in again to verify the
favorite persists until the container stops. Ctrl+C ends the exercise.

This test-only gateway is excluded from the image. It simulates identity
selection and signs short-lived tokens using a disposable key. Anyone who
can reach it can select the owner. Keep it on loopback with synthetic data
only. It does not test a real provider callback, MFA, HTTPS or provider logout.

## HTTPS identity integration test

Run this optional test from the checkout with Docker running and loopback
ports 29443 and 29444 free. It pulls the official Keycloak image if missing.

```sh
.venv/bin/python -m pip install -r requirements-lab.txt
PYTHONPATH=. .venv/bin/python tests/oidc_flow.py
```

The test starts a disposable Keycloak realm in Docker and a Python gateway
on the host. The HTTPS client trusts temporary certificates for this process
only. Each run generates temporary passwords and TOTP secrets. Both synthetic
accounts complete MFA. Only the verified owner email can open the notebook.
The test checks a wrong code, PKCE, callback reuse, session revocation and
silent sign-in before and after provider logout. The container and temporary
files are removed on normal exit.

This is an automated protocol test. The driver handles both factors for
fictional accounts. It does not test browser cookie enforcement, a physical
authenticator, production identity enrollment or a hosted reverse proxy.
Keep the test gateway and Keycloak development realm out of deployments.

## Interactive macOS Herd rehearsal

Herd terminates HTTPS for the Python gateway and the disposable Keycloak
realm. The project can stay in a parked directory. The proxy takes precedence
over the parked site. With Docker Desktop running and the lab requirements
installed, configure two unused Herd names once.

```sh
herd proxy keepsakes http://127.0.0.1:19444 --secure
herd proxy keepsakes-id https://127.0.0.1:19443 --secure
```

Check that both Herd sites listen on loopback only. Run the automated flow
before starting the interactive server. The two modes share ports.

```sh
KEEPSAKES_HERD_LAB=1 PYTHONPATH=. .venv/bin/python tests/oidc_flow.py
./Start-Herd.command
```

Open https://keepsakes.test/ and sign in as owner with the password from
the private file named in Terminal. Enroll a temporary authenticator entry
using the provider's first-login setup. The interactive realm contains only
this synthetic owner. Leave the terminal open. Ctrl+C stops the foreground
launcher and normally removes the realm and password file. After a forced
shutdown check for a leftover lab container and owner file before restarting.
Each new launch creates fresh credentials and an empty Saved database.
Remove obsolete lab entries from your authenticator after stopping the lab.

These are development proxies. When the launcher stops, the proxy URLs can
return 502 until restarted. Use `herd unproxy keepsakes` and
`herd unproxy keepsakes-id` to remove these two proxies if retiring the lab.
Do not expose the lab publicly or mount real collections.

## Authenticated private catalog on Herd

For an already enrolled local owner, Start-Herd-Library.command serves the
existing library.toml and personal.sqlite3 under ~/InstanceKeepsakes through
the same loopback viewers as the desktop homepage. Install requirements-lab.txt.
Keep the viewers and enrolled identity service running. Pin the verified
RSA public PEM of the enrolled realm in ~/InstanceKeepsakes/herd-issuer.pem.
Never trust an arbitrary replacement realm or copy a private key into that file.
The launcher checks the pinned key against the local issuer and refuses a mismatch.

The real gateway listens on 127.0.0.1:19445. Switch the Herd proxy after
starting it with `herd proxy keepsakes http://127.0.0.1:19445 --secure`.
Use 19443 only for disposable rehearsals. The persistent provider uses 19446. The earlier 19444 route serves only
the rehearsal. The old notebook URL returns to the library homepage after login.
Do not switch back to the automated Herd test while using the enrolled realm.
The direct integration suite uses separate ports.

The interactive lab is temporary. A persistent installation uses the separate
PostgreSQL-backed identity service described below. The two library interfaces
share edits. Signing out of Herd leaves the separate localhost viewers accessible
to local processes and users. Do not publish the local ports or the lab gateway.

## Persistent macOS startup

For an already provisioned Mac, use the user LaunchAgent to start Herd,
Docker Desktop, the local library, identity and the authenticated gateway
at graphical login. The app requires an enrolled realm and verified issuer
pin. It never provisions a new identity or silently accepts a different key.

The two existing containers share the dedicated keepsakes-private network.
The keepsakes-db PostgreSQL 17 service has no published ports and mounts
the keepsakes-pg17 volume at /var/lib/postgresql/data. The keepsakes-identity
service uses this database and publishes HTTPS only at 127.0.0.1:19446.
Herd proxies keepsakes-id.test there and keepsakes.test to 127.0.0.1:19445.
Private database credentials, TLS files, the catalog and saved annotations
stay outside this repository. Never prune the identity volume. Back up the
database separately from Saved pages.

After provisioning, install once as the Mac user from this checkout.

```sh
.venv/bin/python desktop.py --install
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/local.keepsakes.desktop.plist
launchctl print "gui/$(id -u)/local.keepsakes.desktop"
```

The agent checks every 15 seconds, waits for PostgreSQL health and issuer
discovery, and reuses active viewers. Logs are under ~/InstanceKeepsakes in
desktop.log and desktop-errors.log. If Docker Desktop is quit while logged
in, reopen it to resume the identity services. An in-memory web session can
expire on restart. The database preserves password and MFA enrollment.
To suspend supervision, run
`launchctl bootout "gui/$(id -u)/local.keepsakes.desktop"` before stopping
the dedicated containers. This does not disable the separate backup job.

## Built-in owner login for Herd

Install requirements-lab.txt in the local virtual environment. Run
Setup-Login.command in a private Terminal, enroll a separate authenticator
entry, and store the one-time recovery codes offline. Each recovery code
replaces one authenticator code and still requires the password. There is
no web registration or email reset. The email is a local login identifier.
Keep the original OIDC enrollment until the owner verifies the new login.

The default remains OIDC. After enrollment, create the empty file
~/InstanceKeepsakes/identity/use-builtin and reload local.keepsakes.desktop
with launchctl bootout and bootstrap. This selects AUTH_PROVIDER=builtin
in the Herd process only and skips Docker startup. Remove the marker and
reload to return to OIDC. Cloud mode continues to require OIDC.
Use the HTTPS Herd domain. Separate loopback viewers remain accessible
to local processes without this login.

The private identity/builtin directory contains the SQLite database and
seed encryption key. Protect both together as credentials. The Saved backup
does not include them. Sessions last 12 hours. Run
`.venv/bin/python builtin_auth.py --revoke-all` to revoke all built-in
sessions. Five failed attempts block sign-in for up to five minutes.

For the loopback Herd site at keepsakes.test only, set AUTH_MFA_ENABLED=false
in the private .env to accept the enrolled email or owner with the existing
password. AUTH_SESSION_DAYS=30 sets a 30-day session. The default is 12 hours.
Restart the Herd gateway after changes. Restore AUTH_MFA_ENABLED=true to
require a second factor after signing in with the enrolled email or owner.
The dialog opens after password verification. Its five-minute deadline
survives page refreshes. Five incorrect codes end pending challenges and
limit retries for up to five minutes. Use the recovery option for a single-use
code. The timer measures the sign-in window, independent of TOTP rotation. Password-only sessions
cannot authorize MFA requests. Revoke all sessions before switching policies
if you want previously issued cookies to stay invalid across future switches.

## Archive image viewer

Open a thumbnail to zoom, swipe or move with the arrow keys. Escape closes
the viewer. The sequence follows the current page, including distinct claims
that reuse an image. Photo tile text still opens the item. Videos keep their
original controls. The overlay links to the item, Pay Code or voucher when
available. Without JavaScript the original MkDocs links remain usable.

The local static/photoswipe directory contains PhotoSwipe 5.4.4 from npm
under its included MIT license (distribution CSS and ES module, with whitespace
normalized). No runtime CDN is required. Uncached originals still require
their configured media storage. Keep both the license and module when upgrading.
Run node tests/gallery.cjs with Playwright and Chromium installed to exercise
the viewer on synthetic pages at desktop and mobile widths.

### Photo Memories layout

Album and Compact use the same photo order, dates and links. The layout reads
the dimensions of all thumbnails in a single photo-only grid and rearranges
rows when its width changes. It leaves mixed timelines and other media grids
alone. The original MkDocs layout is available without JavaScript.

The bundled justified-layout 4.1.0 browser distribution has a module-local
loader and a default export in static/justified-layout/layout.js. Its package
metadata lists ISC while the distributed LICENSE file states MIT. The original
copyright and license text are included in static/justified-layout/LICENSE.

### Redemption journals

X-Change and Redeem-X use the existing archive HTML. Click a transaction
column heading to cycle through ascending, descending and original order.
Sorting applies only to the current table, including hidden filter rows.
Missing amounts sort last. PHP minor units retain their source value with
an exact peso equivalent above it. Claim and voucher summaries repeat
recorded amounts without recalculating payouts or inferring success.
The original voucher table remains available under its disclosure.
No new network services, indexes or archive rebuilds are needed.

Run node tests/journal.cjs with Playwright on the module path to check
synthetic journal data. Run node tests/gallery.cjs to check the image viewer.

## Unified timeline

For each participating collection set one inline timeline entry in the private
library.toml. The existing search path locates the published site. These are
examples for three separate collections.

```toml
timeline = { kind = "album", source = "photos/inventory/manifest.json" }
```

```toml
timeline = { kind = "claims", source = "archive/extracted/snapshot/redemptions.json" }
```

```toml
timeline = { kind = "vouchers", source = "legacy/site/redemptions/index.html" }
```

Run `.venv/bin/python timeline.py` with requirements-lab.txt installed on the
private Mac after rebuilding a source archive or changing configured paths.
The builder checks the item pages and thumbnail files, then writes a private
timelines/<port>.json file per collection beside the catalog. Keep these
indexes outside Git. An overwritten source at the same path needs an explicit
rebuild. Serving prebuilt indexes does not require access to the original
database. The local loopback library has the same privacy limits as the
other archive pages. Use the authenticated Herd site for protected viewing.

The Timeline link opens /timeline. Camera times retain the original clock
values. Estimated file modification dates use Manila time and are opt-in.
Undated items appear last. Claims use completion first, then attempt time,
converted to Manila. Voucher entries use the published redemption minute.
All attempts retain their source status, including failures. The timeline
does not calculate totals. Filters and the displayed entry count are retained
in the URL fragment for return navigation. Source references, archive page
links and thumbnail paths are private. Original filenames, contact numbers,
coordinates and payout details are omitted from the timeline index.

## Curated albums

Open Albums to create a named collection, or choose + Album on the Timeline,
Saved, or an archive page with the saved widget enabled. On an archive page
the button adds the current page. To collect one photo from a gallery,
open its item page first. A claim or voucher link retains its full context.
Pages can appear in multiple albums and only once per album.

Use Earlier and Later to arrange pages. The first item with a timeline
thumbnail provides the cover. Entries without previews remain browsable
as links. A missing source is marked unavailable. Keep catalog identities
and page paths stable when rebuilding archives.

Album names, page titles, ordering and references are stored in the private
personal.sqlite3 database shared with Saved. Anyone with library access can
edit them. Existing encrypted Saved snapshots include the album tables
when present. The saved-page count excludes album memberships. Back up
the underlying archives separately. Deleting an album removes only its
membership records and name. It leaves archive files and annotations intact.

Run node tests/albums.cjs from the repository root with Playwright on the
module path and the Python virtual environment installed. The test uses a
temporary catalog, database and loopback server.

## People

Open People to create or find a profile. Use + Person on a Timeline card,
Saved page, album entry or archive toolbar to link a page to a profile.
For a single photograph, open its item page first. The directory also
links to the original People and Redeemers sections when configured in
the catalog. Linking an archive profile does not link all its transactions.

Profiles with the same name can have different distinguishing labels.
Each profile can have one association per page with an editable role and
context note. Several people can share a page. No identities are inferred
from faces, names, phone numbers or matching files. Dates and previews
come from the existing timeline when available.

Profiles and link notes share the private Saved database and its encrypted
backup. Anyone with access to this library can view and edit them. Page
titles may contain sensitive information. Removing a profile deletes its
links and context notes while preserving the original pages, other people,
albums and Saved annotations. The disposable tests/albums.cjs browser
suite covers both album and profile workflows.

## Encrypted viewer cache

On a provisioned Mac with the library lock, use Python 3.12 or later and the
lab dependencies. Run `.venv/bin/python build_viewer_cache.py --help` for the
build options. Use the verified viewer support and stamp supplement packages
and trusted SHA-256 receipts. The builder accepts encrypted local copies or
downloads from Spaces when given the bucket, region and credentials file.
It needs the recovery identity and all three original media identities. Keep
these outside Git. Rebuilds require the same identities used for enrollment.

Choose an unused private staging path beside `identity/library-lock/media.vault`.
The builder validates package checksums, age decryption and both internal
manifests, then reopens each encrypted entry. Use `viewer.cache` as the final
filename and create the `viewer.required` marker in that folder. Keep the marker
in place during recovery. If the cache is missing or unreadable, unlock fails.
Restart the supervised gateway and unlock again after a change.

The cache is a fixed snapshot. The active gateway reads archive pages, search
sources, timelines, previews and stamps through the unlocked session. It needs
only the media read credential for uncached originals. A cache rebuild does
not restore the personal SQLite database, login pair, passphrase or credentials.
Retain protected backups. The older standalone sites and local source files
are separate copies and must be accounted for before any removal.
