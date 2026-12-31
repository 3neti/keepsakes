import json
from html import unescape
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

import app


class LibraryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.catalog = Path(directory.name) / "library.toml"
        self.enterContext(patch.object(app.settings, "data", self.catalog.parent))
        self.catalog.write_text("""[[collection]]
title = "Example <album>"
description = "Local pictures"
label = "Gallery"
port = 9101
index = "index.json"
prefix = "/media/"
links = { Photos = "photos" }
""")
        self.catalog.with_name("index.json").write_text(
            '{"/media/a":"one","/media/b":"one","/thumb/c":"two"}')
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app),
                                        base_url="http://127.0.0.1:8780")
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(patch.object(app, "CATALOG", self.catalog))

    @patch.object(app, "viewer_online", return_value=True)
    async def test_library(self, _):
        page = await self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Example &lt;album&gt;", page.text)
        self.assertIn("1 item<", page.text)
        self.assertIn("/view/9101/photos/", page.text)
        self.assertIn("no-store", page.headers["cache-control"])
        self.assertNotIn("index.json", page.text)

    @patch.object(app, "viewer_online", return_value=False)
    async def test_stopped_and_unconfigured(self, _):
        self.assertIn("Viewer stopped", (await self.client.get("/")).text)
        self.catalog.unlink()
        self.assertIn("No collections configured", (await self.client.get("/")).text)

    async def test_manual_serves_only_generated_edition(self):
        root = self.catalog.parent
        self.enterContext(patch.object(app.settings, "data", root))
        self.assertEqual((await self.client.get("/manual/")).status_code, 503)
        site = root / "handbook/site"
        (site / "emergency").mkdir(parents=True)
        private = site.parent / "private-inventory.yml"
        private.write_text("private")
        (site / "index.html").write_text("<head></head><p>Guide</p>")
        (site / "emergency/index.html").write_text("Emergency")
        (site / "link.html").symlink_to(private)
        self.assertIn("/manual/emergency/", (await self.client.get("/")).text)
        self.assertIn("Guide", (await self.client.get("/manual/")).text)
        self.assertEqual((await self.client.get("/manual/emergency/")).text, "Emergency")
        for path in ("private-inventory.yml", "%2e%2e/private-inventory.yml", "link.html"):
            self.assertEqual((await self.client.get("/manual/" + path)).status_code, 404)

    async def test_rejects_external_and_unlisted_requests(self):
        for header in [{"host": "example.org"}, {"sec-fetch-site": "cross-site"}]:
            self.assertEqual((await self.client.get("/", headers=header)).status_code, 403)
        for route in ["/library.toml", "/index.json", "/docs", "/view/9911/",
                      "/view/9101//example.org", "/view/9101/%2e%2e/file"]:
            self.assertEqual((await self.client.get(route, follow_redirects=False)).status_code, 404)
        self.assertEqual((await self.client.post("/view/9101/")).status_code, 405)

    async def test_rejects_recursive_viewer(self):
        self.catalog.write_text(self.catalog.read_text().replace("9101", "8780"))
        self.assertEqual((await self.client.get("/")).status_code, 503)

    async def test_collection_presentation_is_scoped_and_escaped(self):
        base = self.catalog.read_text()
        self.catalog.write_text(base + 'presentation = {layout="standard", widgets=[], navigation="sections"}\n'
                                + base.replace("9101", "9102").replace("Photos", '"<b>"') +
                                'presentation = {layout="album", density="compact", navigation="sections"}\n')
        def serve(request):
            return httpx.Response(200, headers={"Content-Type": "text/html"},
                                  stream=httpx.ByteStream(b"<html><head></head><body></body></html>"))
        client = httpx.AsyncClient(transport=httpx.MockTransport(serve))
        with patch.object(app.httpx, "AsyncClient", return_value=client):
            simple = (await self.client.get("/view/9101/")).text
        self.assertNotIn("gallery.js", simple)
        self.assertIn("personal.js", simple)
        self.assertNotIn("index.json", simple)
        card = app.read_catalog(self.catalog)[1]
        page = app.decorate(b"<head></head>", card["presentation"]).decode()
        self.assertNotIn("<b>", page)
        options = json.loads(unescape(page.split('content="')[1].split('"')[0]))
        self.assertEqual(options, dict(layout="album", widgets=["lightbox", "saved"],
                                       density="compact", sections={"<b>": "photos"}))

    async def test_shell_follows_available_collections_on_library_and_archive_pages(self):
        with self.catalog.open("a") as f:
            f.write("""
[[collection]]
title = "Herd private"
label = "Archive"
description = "Protected"
port = 9102
index = "another.json"
herd_site = true
""")
        archive = app.decorate(b'<html><head></head><body dir="ltr"><main>Archive</main></body></html>').decode()
        self.assertIn('<body dir="ltr">', archive)
        self.assertIn('<main>Archive</main>', archive)
        for page in [archive, (await self.client.get("/saved")).text, (await self.client.get("/people")).text]:
            self.assertEqual(page.count('id="ks-shell"'), 1)
            self.assertIn('/static/shell.js', page)
            self.assertIn('/static/shell.css', page)
            self.assertIn('href="/#library-search"', page)
            self.assertIn('href="/view/9101/"', page)
            self.assertIn('Example &lt;album&gt;', page)
            self.assertNotIn('Herd private', page)
            self.assertNotIn('id="ks-museum"', page)
            self.assertNotIn('index.json', page)

    async def test_invalid_presentation_rejected(self):
        base = self.catalog.read_text()
        for invalid in ('layout="script"', 'widgets=["remote"]', 'widgets=["saved","saved"]',
                        'layout="standard", widgets=["sorting"]', 'density="huge"',
                        'layout="journal", density="compact"', 'navigation="https://example.org"',
                        'typo=true', 'widgets="lightbox"'):
            with self.subTest(invalid=invalid):
                self.catalog.write_text(base + "presentation = {" + invalid + "}\n")
                self.assertEqual((await self.client.get("/")).status_code, 503)
        self.catalog.write_text(base + base)
        self.assertEqual((await self.client.get("/")).status_code, 503)

    async def test_gallery_assets_are_local_and_archive_only(self):
        page = app.decorate(b"<html><head></head><body>Archive</body></html>")
        for asset in ("gallery.js", "gallery.css", "photoswipe/photoswipe.css",
                      "photoswipe/photoswipe.esm.min.js"):
            url = "/static/" + asset
            if not asset.endswith(".min.js"):
                self.assertIn(url.encode(), page)
            self.assertEqual((await self.client.get(url)).status_code, 200)
        for module in ("album.js", "justified-layout/layout.js", "journal.js"):
            reply = await self.client.get("/static/" + module)
            self.assertEqual(reply.status_code, 200)
            self.assertIn("javascript", reply.headers["content-type"])
        self.assertNotIn(b"gallery.js", (await self.client.get("/saved")).content)
        self.assertNotIn(b"https://", page)

    async def test_relay_only_sends_range(self):
        def handle(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:9101/photos/sample")
            self.assertNotIn("authorization", request.headers)
            self.assertNotIn("cookie", request.headers)
            self.assertEqual(request.headers["range"], "bytes=0-1")
            return httpx.Response(206, stream=httpx.ByteStream(b"ok"),
                                  headers={"Content-Range": "bytes 0-1/20", "Set-Cookie": "x=1"})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with patch.object(app.httpx, "AsyncClient", return_value=client):
            reply = await self.client.get("/view/9101/photos/sample", headers={
                "Authorization": "test", "Cookie": "test=1", "Range": "bytes=0-1"})
        self.assertEqual(reply.status_code, 206)
        self.assertEqual(reply.content, b"ok")
        self.assertNotIn("set-cookie", reply.headers)
        self.assertEqual(reply.headers["content-range"], "bytes 0-1/20")
