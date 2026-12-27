# My Keepsakes

A local FastAPI homepage for trusted, independently running MkDocs viewers.
It searches local MkDocs indexes, checks viewer availability and
relays read-only pages and media through one loopback address.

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

## Boundaries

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
