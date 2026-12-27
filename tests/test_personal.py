import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import app


class PersonalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.catalog = self.root / "library.toml"
        self.catalog.write_text("".join(f"""
[[collection]]
port={port}
index="{port}.json"
title="Shelf {port}"
description=""
label=""
search="site/search/search_index.json"
""" for port in (8101, 8102)))
        (self.root / "site").mkdir()
        (self.root / "site/index.html").write_text("original")
        self.enterContext(patch.object(app, "CATALOG", self.catalog))
        self.enterContext(patch.object(app.settings, "data", self.root))
        origin = "http://127.0.0.1:8780"
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app.app), base_url=origin, headers={"Origin": origin}))

    async def post(self, action="save", **values):
        return await self.client.post("/personal", json={"action": action, "port": 8101, **values})

    async def test_persist_and_clear(self):
        data = (await self.post(path="index.html", favorite=True, note="<test>",
                                tags=[" Trip ", "trip", "2025"])).json()
        self.assertEqual(data["tags"], ["Trip", "2025"])
        self.assertEqual((await self.post("read")).json(), data)
        self.assertEqual((await self.post("list")).json(), [data])
        self.assertFalse((await self.post("read", port=8102)).json()["favorite"])
        self.assertEqual((self.root / "personal.sqlite3").stat().st_mode & 0o777, 0o600)
        self.assertEqual((await self.post()).status_code, 409)
        self.assertEqual((await self.post(version=data["version"])).status_code, 200)
        self.assertEqual((await self.post("list")).json(), [])
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_invalid_inputs(self):
        for path in ("../index.html", "/index.html", "missing/", "a.png"):
            self.assertEqual((await self.post(path=path)).status_code, 404)
        self.assertEqual((await self.post(port=9000)).status_code, 404)
        self.assertEqual((await self.post(tags=["x" * 41])).status_code, 400)
        self.assertEqual((await self.post(note="a" * 5001)).status_code, 400)
        self.client.headers["Origin"] = "https://example.org"
        self.assertEqual((await self.post("list")).status_code, 403)

    async def test_reassigned_port(self):
        await self.post(note="memo")
        self.catalog.write_text(self.catalog.read_text().replace("port=8101", "port=8103"))
        self.assertEqual((await self.post("read", port=8103)).json()["note"], "memo")
        self.assertIn("Saved pages", (await self.client.get("/saved")).text)
