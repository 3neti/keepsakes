import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import app
import launch
from library_search import LibrarySearch


class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(app.settings, "data", self.root))
        self.cards = []
        for port in (9101, 9102):
            folder = self.root / str(port)
            folder.mkdir()
            self.cards.append(dict(port=port, title=str(port), search=f"{port}/search_index.json"))
            docs = [{"title": "Notes", "text": "<em>Bright</em> &amp; blue", "location": "sea/"},
                    {"title": "Waves", "text": "Café <b>sky</b>", "location": "sea/#waves"},
                    {"title": "Invalid", "text": "Blue", "location": "../file"}]
            (folder / "search_index.json").write_text(json.dumps({"docs": docs}))
        self.index = LibrarySearch()
        self.addCleanup(self.index.close)

    def test_grouping_scope_and_normalization(self):
        result = self.index.query(self.root, self.cards, 'bright "caf"')
        self.assertEqual(result["total"], 2)
        self.assertIn("Bright & blue", result["rows"][0]["excerpt"])
        scoped = self.index.query(self.root, self.cards, "waves", 9102)
        self.assertEqual([r["url"] for r in scoped["rows"]], ["/view/9102/sea/"])
        self.assertEqual(self.index.query(self.root, self.cards, '""*')['total'], 0)

    def test_rebuild_and_missing(self):
        self.index.query(self.root, self.cards, "blue")
        (self.root / self.cards[0]["search"]).unlink()
        result = self.index.query(self.root, self.cards, "blue")
        self.assertEqual(result["missing"], ["9101"])
        self.assertEqual(result["total"], 1)

    async def test_search_privacy(self):
        origin = "http://127.0.0.1:8780"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app), base_url=origin) as client:
            with patch.object(app, "read_catalog", return_value=self.cards), patch.object(
                app, "CATALOG", self.root / "library.toml"
            ), patch.object(app, "search_index", self.index):
                headers = {"Origin": origin}
                for bad in [{}, {"Origin": "https://example.com"}]:
                    self.assertEqual((await client.post("/search", headers=bad, json={"query": "sky"})).status_code, 403)
                result = await client.post("/search", headers=headers, json={"query": "sky"})
                self.assertEqual(result.json()["total"], 2)
                self.assertIn("no-store", result.headers["cache-control"])
                invalid = await client.post("/search", headers=headers, json={"query": "a"*161})
                self.assertEqual(invalid.status_code, 400)


class LauncherTests(unittest.TestCase):
    @patch.object(launch, "wait_ready")
    @patch.object(launch.subprocess, "Popen")
    @patch.object(launch, "viewer_online", side_effect=lambda port: port != 9102)
    def test_reuse_and_cleanup(self, online, spawn, wait):
        spawn.return_value.poll.return_value = None
        with tempfile.TemporaryDirectory() as tmp:
            cards = [dict(port=9101), dict(port=9102, gateway="gallery/gateway.py",
                                           python=".venv/bin/python")]
            with launch.services(cards, Path(tmp)) as owned:
                self.assertEqual(len(owned), 1)
                spawn.assert_called_once()
                wait.assert_called_once_with(spawn.return_value, 9102)
            spawn.return_value.terminate.assert_called_once()

    def test_rejects_external_gateway(self):
        with self.assertRaises(ValueError):
            launch.command(Path("/tmp/catalog"), {"gateway": "../gateway.py"})
