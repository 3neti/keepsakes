"""Encrypted fixture with the existing MkDocs structure, no live archives or accounts."""
from pathlib import Path
import json
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from jinja2 import Environment, FileSystemLoader

from cloud_view import Collection
from library_lock import LibraryLock, MEDIA
from personal import page_key
from photo_batches import MANIFEST, PHOTO_CATEGORIES, PHOTO_KEY, PhotoBatches, Selection, digest
from photo_imports import enhance
from photo_projection import SEARCH, SITE, encode, refresh
from viewer_cache import Viewer, write_cache
import timeline


def create_library(root, identity):
    folder = root / "identity/library-lock"
    folder.mkdir(parents=True)
    keys = dict.fromkeys(MEDIA, "synthetic")
    keys[PHOTO_KEY] = identity
    first = digest(b"historical")
    row = dict(sha=first, id=first[:12], cat="photos", day="Undated", basis="Undated")
    spec = dict(kind="album", source=MANIFEST)
    shelves = "".join(f'<a href="{key}/">{key}<b>{int(key=="photos")}</b></a>'
                      for key in PHOTO_CATEGORIES)
    config = f'''[[collection]]
title = "Photo Memories"
label = "Personal"
description = "Fixture"
index = "{PHOTO_KEY}"
search = "{SEARCH}"
prefix = "/originals/"
port = 8772
timeline = {{kind="album",source="{MANIFEST}"}}
'''
    pages = {
        "library.toml": config.encode(),
        PHOTO_KEY: encode({"/originals/synthetic.png": "old"}),
        "photo-memories/media-library/index.json": b"{}",
        MANIFEST: encode([row]),
        "timelines/8772.json": encode(dict(identity=PHOTO_KEY, source=spec, events=list(timeline.album([row])))),
        SEARCH: encode(dict(docs=[dict(location="", title="Home", text="Historical")])),
        SITE + "thumbs/" + first[:12] + ".jpg": b"old",
    }
    def html(body):
        return ('<html><head><title>Photo Memories</title></head><body><article class="md-typeset">'
                + body + '</article></body></html>').encode()

    pages[SITE + "index.html"] = html('1 still images · 1 originals' + shelves + '<div class="album"></div>')
    pages[SITE + "timeline/index.html"] = html('<h1>Timeline</h1><h2 id="undated">Undated</h2><div class="album"></div>')
    pages[SITE + "item/" + first[:12] + "/index.html"] = html("Historical only")
    for cat in PHOTO_CATEGORIES:
        pages[SITE + cat + "/index.html"] = html(f'<p>{int(cat=="photos")} items.</p><div class="album"></div>')
    cache = folder / "viewer.cache"
    write_cache(cache, keys, pages.items())
    cache.chmod(0o600)
    (root / "recovery").mkdir()
    receipt = dict(source=MANIFEST, batches=[dict(day="2020-01-01", label="Historical",
                                                 members=[digest(first.encode())])])
    (root / "recovery/photo-imports.json").write_bytes(encode(receipt))
    return cache, keys


def render_response(viewer, keys, root, path, request):
    card = dict(port=8772, identity=PHOTO_KEY, search=SEARCH, url="/view/8772/",
                timeline=dict(kind="album", source=MANIFEST), title="Photo Memories")
    catalog = viewer.catalog
    collection = Collection(SimpleNamespace(data=root), card, keys, catalog=catalog)
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1]/"templates"), autoescape=True)
    return collection.response(path, request, lambda content: enhance(
        content, catalog.parent, root, card, path, request.query_params, env))


class ProjectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.cache, self.keys = create_library(self.root, "AGE-SECRET-KEY-1" + "A"*58)
        self.original = self.cache.read_bytes()
        self.receipt = self.root / "recovery/photo-imports.json"
        self.before = self.receipt.read_bytes()
        self.viewer = Viewer(self.cache, self.keys)
        self.addCleanup(self.viewer.close)
        self.vault = SimpleNamespace(keys=self.keys, viewer=self.viewer, session="test", deadline=time.time()+300)
        self.store = PhotoBatches(self.root, self.vault, "test")
        self.enterContext(patch("photo_batches.render", return_value=(
            "image/png", {"thumb": b"thumbnail", "preview": b"preview"})))

    def page(self, path="", **query):
        result = render_response(self.viewer, self.keys, self.root, path,
                                 SimpleNamespace(method="GET", headers={}, query_params=query))
        self.assertEqual(result.status_code, 200)
        return result.body.decode()

    def test_recent_after_recovery_without_historical_receipt(self):
        self.receipt.rename(self.root / "offline.json")
        self.store.commit("New photos", [b"captured"])
        self.assertTrue(refresh(self.store))
        recent = self.page("photos/", recent="1")
        self.assertIn("Unknown import", recent)
        self.assertIn("New photos", recent)

    def test_gallery_and_search_refresh_twice(self):
        import app
        def cards():
            return app.read_catalog(self.viewer.catalog, include_herd=True)
        def search():
            return self.viewer.search.query(self.viewer.catalog.parent, cards(), "Botanical", 8772)

        self.assertEqual(search()["total"], 0)
        self.assertEqual(cards()[0]["count"], 1)
        selected = [Selection(cat.encode(), cat, digest(cat.encode())) for cat in sorted(PHOTO_CATEGORIES)]
        self.store.commit('Botanical <script>alert(1)</script>', selected)
        self.assertTrue(refresh(self.store))
        self.assertEqual(cards()[0]["count"], 6)
        self.assertIn("6 originals", self.page())
        self.assertEqual(search()["total"], 5)
        for item in selected:
            ref = item.reviewed_sha[:12]
            route = f"item/{ref}/"
            self.assertEqual(self.page(item.category + "/").count('href="../' + route + '"'), 1)
            self.assertIn("Botanical", self.page(route))
            self.assertNotIn("Historical only", self.page(route))
            self.assertNotIn("<script>", self.page(route))
            self.assertEqual(self.page(f"thumbs/{ref}.jpg"), "thumbnail")
            self.assertEqual(self.page(f"previews/{ref}.jpg"), "preview")
            self.assertEqual(page_key(self.viewer.catalog.parent, cards()[0], route), (PHOTO_KEY, route))
        self.assertIn("2 items.", self.page("photos/"))
        self.assertIn("1 item.", self.page("chats/"))
        self.assertIn("5 local imports", self.page("timeline/"))
        events, missing = timeline.entries(self.viewer.catalog.parent, cards())
        self.assertFalse(missing)
        self.assertEqual(len(events), 6)
        self.assertTrue(all(e["date"] == "" for e in events))
        recent = self.page("photos/", recent="1", cat="signatures")
        self.assertIn("1 of 6 items", recent)
        self.assertIn("6 of 6 items", self.page("photos/", recent="1", date="unknown"))
        self.assertIn("0 of 6 items", self.page("photos/", recent="1", date="captured"))
        self.store.commit("Botanical second", [b"later", selected[0]])
        self.assertTrue(refresh(self.store))
        self.assertTrue(refresh(self.store))
        self.assertEqual(search()["total"], 6)
        self.assertEqual(cards()[0]["count"], 7)
        recent = self.page("photos/", recent="1")
        self.assertIn("7 of 7 items", recent)
        self.assertEqual(recent.count('<b class="ks-new">New</b>'), 2)  # legend + newest tile
        self.assertIn("1 of 7 items", self.page("photos/", recent="1", batch="2"))
        self.assertEqual(self.original, self.cache.read_bytes())
        self.assertEqual(self.before, self.receipt.read_bytes())

    async def test_reopen_and_lock(self):
        self.store.commit("Trip", [b"new"])
        vault_file = self.cache.with_name("media.vault")
        vault_file.write_bytes(b"synthetic")
        vault_file.chmod(0o600)
        lock = LibraryLock(vault_file)
        self.addCleanup(lock.clear)
        async def stream():
            yield b"phrase=example"
        request = SimpleNamespace(method="POST", headers={"content-type":"application/x-www-form-urlencoded"},
                                  stream=stream)
        with patch("library_lock.unseal", return_value=self.keys):
            self.assertEqual((await lock.unlock(request, "next")).status_code, 303)
        page = lock.viewer.catalog.parent / SITE / "photos/index.html"
        self.assertIn("Trip", page.read_text())
        lock.clear()
        with self.assertRaises(PermissionError):
            page.read_text()

    def test_corrupt_increment_keeps_base_available(self):
        self.store.commit("Example", [b"bad"])
        batch, = self.store.folder.glob("*.kphoto")
        batch.write_bytes(b"invalid")
        self.assertFalse(refresh(self.store))
        self.assertTrue(self.viewer.photo_error)
        self.assertIn("1 originals", self.page())
