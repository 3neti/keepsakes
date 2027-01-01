"""Session-only Photo Memories pages over the immutable MkDocs viewer and encrypted batches."""
from collections import ChainMap, Counter
from datetime import date
from html import escape
import json
import re
import tomllib
from zipfile import BadZipFile

from cryptography.exceptions import InvalidTag
from cryptography.fernet import InvalidToken

from photo_batches import MANIFEST, PHOTO_CATEGORIES, PHOTO_KEY, digest
from timeline import CATEGORIES, album, validate
from viewer_cache import MemoryPath

SITE = "photo-memories/media-library/site/"
SEARCH = SITE + "search/search_index.json"


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def insert(page, marker, fragment):
    if marker not in page:
        raise ValueError("Unrecognized Photo Memories page")
    return page.replace(marker, marker + fragment, 1)


def tile(row, prefix="../"):
    ref = row["id"]
    title = escape(row["title"])
    return (f'<a class="tile {row["cat"]}" href="{prefix}item/{ref}/">'
            f'<img loading="lazy" alt="{title}" src="{prefix}thumbs/{ref}.jpg">'
            f'<span>{title}</span><small>Imported {row["imported"]}</small></a>')


def detail_shell(page):
    # Keep the frozen two-level MkDocs navigation and asset paths only.
    page, count = re.subn(r'<article\b[^>]*>.*?</article>', '<article class="md-content__inner md-typeset">'
                          '<!--photo--></article>', page, count=1, flags=re.S)
    if not count:
        raise ValueError("Missing item template")
    page = re.sub(r'<title>.*?</title>', '<title><!--title--> · Photo Memories</title>', page, count=1)
    return re.sub(r'href="#[^"]+" class="md-skip"', 'href="#photo" class="md-skip"', page)


def detail(row, siblings, pos):
    ref = row["id"]
    title = escape(row["title"])
    cat = row["cat"]
    links = [f'<a href="../../{cat}/">{CATEGORIES[cat]}</a>']
    if pos:
        links.insert(0, f'<a href="../{siblings[pos-1]["id"]}/">← Previous</a>')
    if pos + 1 < len(siblings):
        links.append(f'<a href="../{siblings[pos+1]["id"]}/">Next →</a>')
    return (f'<div class="paging">{" ".join(links)}</div><h1 id="photo">{title}</h1>'
            f'<div class="detail"><a href="../../previews/{ref}.jpg">'
            f'<img alt="{title}" src="../../previews/{ref}.jpg"></a></div>'
            f'<p>Imported {row["imported"]} · Capture date unknown</p>'
            '<p>Stored in an encrypted local batch. Keep the source until backup is verified.</p>'
            '<p><a href="../../photos/?recent=1">Recently Added</a></p>')


class PhotoProjection:
    """MemoryPath adapter. Keep only the catalog in memory, decrypt images on demand."""

    def __init__(self, store, batches):
        self.store = store
        self.base = store.viewer
        self.pages = {}
        self.images = {}
        self.details = {}
        self.receipts = []
        index = {}
        self.index = ChainMap(index, self.base.index)
        card, = [c for c in tomllib.loads(self.base.read("library.toml").decode())["collection"]
                 if c["index"] == PHOTO_KEY]
        if card["search"] != SEARCH or card["timeline"]["source"] != MANIFEST:
            raise ValueError("Mismatched photo collection")
        archived = json.loads(self.base.read(MANIFEST))
        seen = {row["id"]: row["sha"] for row in archived}
        rows = []
        groups = []
        for batch in batches:
            members = []
            offset = len(rows)
            day = date.fromisoformat(batch["day"]).isoformat()
            for number, item in enumerate(batch["rows"], 1):
                sha, ref, cat = item["sha"], item["id"], item["cat"]
                if not re.fullmatch("[a-f0-9]{64}", sha) or ref != sha[:12] or cat not in PHOTO_CATEGORIES:
                    raise ValueError("Invalid photo entry")
                if ref in seen:
                    if seen[ref] != sha:
                        raise ValueError("Photo identifier collision")
                    continue
                seen[ref] = sha
                members.append(digest(sha.encode()))
                title = f'{batch["label"]} · {CATEGORIES[cat]} {number}'
                rows.append(dict(id=ref, sha=sha, cat=cat, title=title, imported=day,
                                 day="Undated", basis="Undated"))
                for folder, kind in (("thumbs", "thumb"), ("previews", "preview")):
                    self.images[f"{SITE}{folder}/{ref}.jpg"] = (batch["id"], ref, kind)
            if members:
                groups.append(rows[offset:])
                self.receipts.append(dict(day=day, label=batch["label"], members=members))
        self.count = len(rows)
        self.revision = int(digest(encode(self.receipts))[:15], 16)
        if not rows:
            return
        self.pages[MANIFEST] = encode(archived + rows)
        self.shell = detail_shell(self.base.read(f'{SITE}item/{archived[0]["id"]}/index.html').decode())
        rows = [row for group in reversed(groups) for row in group]
        self.build_pages(rows, archived)
        self.build_indexes(rows, card)
        for name in self.details.keys() | self.images.keys():
            if name in self.base.index:
                raise ValueError("Photo path collision")
            index[name] = (None, 0, None)
        for name, content in self.pages.items():
            index[name] = (None, len(content), digest(content))

    def build_pages(self, rows, archived):
        counts = Counter(x["cat"] for x in archived + rows)
        total = len(archived) + len(rows)
        home = self.base.read(SITE + "index.html").decode()
        home = re.sub(r'\d+ still images', f'{total - counts["videos"]} still images', home, count=1)
        home = re.sub(r'\d+ originals', f'{total} originals', home, count=1)
        home = insert(home, '<div class="album">', "".join(tile(x, "") for x in rows[:8]))
        for cat in PHOTO_CATEGORIES:
            group = [row for row in rows if row["cat"] == cat]
            if not group:
                continue
            home, changed = re.subn(r'(<a href="' + cat + r'/">[^<]+<b>)\d+</b>',
                                    lambda m: m[1] + str(counts[cat]) + "</b>", home, count=1)
            if not changed:
                raise ValueError("Category missing from Photo Memories")
            name = SITE + cat + "/index.html"
            page = self.base.read(name).decode()
            page = re.sub(r'<p>\d+ items?\.', f"<p>{counts[cat]} {'item' if counts[cat] == 1 else 'items'}.", page, count=1)
            self.pages[name] = insert(page, '<div class="album">', "".join(map(tile, group))).encode()
            for pos, row in enumerate(group):
                self.details[f'{SITE}item/{row["id"]}/index.html'] = (group, pos)
        self.pages[SITE + "index.html"] = home.encode()
        name = SITE + "timeline/index.html"
        page = self.base.read(name).decode()
        marker = '<h2 id="undated">Undated</h2><div class="album">'
        if marker not in page:
            page = page.replace("</article>", marker + "</div></article>", 1)
        page = insert(page, marker, "".join(map(tile, rows)))
        page = insert(page, "</h1>", f'<p><a href="#undated">{len(rows)} local imports without camera dates ↓</a></p>')
        self.pages[name] = page.encode()
        name = SITE + "report/index.html"
        if name in self.base.index:
            page = self.base.read(name).decode()
            self.pages[name] = insert(page, "</h1>", f"<p>{total} originals including {len(rows)} "
                                      "local imports. The historical report below excludes these additions.</p>").encode()

    def build_indexes(self, rows, card):
        name = f'timelines/{card["port"]}.json'
        timeline = json.loads(self.base.read(name))
        if timeline["identity"] != PHOTO_KEY or timeline["source"] != card["timeline"]:
            raise ValueError("Stale photo timeline")
        events = list(album(rows))
        search = json.loads(self.base.read(SEARCH))
        for event, row in zip(events, rows):
            event.update(title=row["title"], large=f'previews/{row["id"]}.jpg')
            validate(event)
            search["docs"].append(dict(location=event["path"], title=escape(row["title"]),
                                       text=f'{row["id"]} · Imported {row["imported"]} · '
                                            f'{CATEGORIES[row["cat"]]} · {row["cat"]} · Undated'))
        timeline["events"] = events + timeline["events"]
        self.pages[name] = encode(timeline)
        self.pages[SEARCH] = encode(search)

    def read(self, name):
        self.store._identity()
        if name in self.images:
            return self.store.read(*self.images[name])
        if name in self.details:
            group, pos = self.details[name]
            row = group[pos]
            return self.shell.replace("<!--title-->", escape(row["title"])).replace(
                "<!--photo-->", detail(row, group, pos)).encode()
        if name in self.pages:
            return self.pages[name]
        return self.base.read(name)


def refresh(store):
    """Swap a complete view only after validation. Keep historical pages usable on failure."""
    if not hasattr(store.viewer, "index"):
        return False
    try:
        batches = store.catalog()
        if not batches:
            return True
        projection = PhotoProjection(store, batches)
        store._identity()
        store.viewer.catalog = MemoryPath("/library/library.toml", viewer=projection)
        store.viewer.photo_error = False
        return True
    except (OSError, ValueError, TypeError, KeyError, IndexError, InvalidTag, InvalidToken, BadZipFile):
        store.viewer.photo_error = True
        return False
