"""Isolated photo import API tests and optional fixture for add_photos.cjs."""
import base64
import hashlib
from pathlib import Path
import secrets
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
import httpx

from builtin_auth import COOKIE
from photo_batches import PHOTO_KEY, inspect_batch
from photo_uploads import PhotoUploads


def fixture(root, origin, published=False):
    site = FastAPI()
    uploads = PhotoUploads()
    viewer = SimpleNamespace(read=lambda _: b"[]")
    vault = SimpleNamespace(keys={PHOTO_KEY: "AGE-SECRET-KEY-PQ-1" + "B"*58},
                            viewer=viewer, session="test", deadline=time.time()+300)
    if published:
        from test_photo_projection import create_library, render_response
        from viewer_cache import Viewer
        cache, vault.keys = create_library(root, vault.keys[PHOTO_KEY])
        viewer = vault.viewer = Viewer(cache, vault.keys)

        @site.get("/view/8772/{path:path}")
        def album(path: str, request: Request):
            response = render_response(viewer, vault.keys, root, path, request)
            if path in {"", "photos/"}:
                picker = Path("templates/add_photos.html").read_bytes()
                return HTMLResponse(response.body.replace(b"</body>", picker + b"</body>"))
            return response

    login = SimpleNamespace(vault=vault, viewer_scope=SimpleNamespace(get=lambda: viewer),
                            session_hash=lambda token: token)
    settings = SimpleNamespace(herd=True, builtin=True, data=root, login=login, origin=origin)
    site.mount("/static", StaticFiles(directory="static"))

    @site.get("/")
    def home():
        return HTMLResponse('<article><nav class="ks-import-nav"></nav></article>' +
                            Path("templates/add_photos.html").read_text())

    @site.post("/photo-import/{action}")
    async def submit(request: Request, action: str):
        request.cookies[COOKIE] = "test"
        request.state.media_keys = vault.keys
        return await uploads.handle(request, settings, action)
    @site.get("/photo-import/{batch}/{item}/{kind}.jpg")
    async def image(request: Request, batch: str, item: str, kind: str):
        request.cookies[COOKIE] = "test"
        request.state.media_keys = vault.keys
        return await uploads.picture(request, settings, batch, item, kind)

    return site, uploads, settings


class UploadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        origin = "https://test.invalid"
        site, self.uploads, self.settings = fixture(self.root, origin)
        self.addCleanup(self.uploads.close)
        self.enterContext(patch("photo_batches.render", return_value=(
            "image/png", {"preview": b"preview", "thumb": b"thumb"})))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=site), base_url=origin + "/photo-import/",
            headers={"origin": origin}))

    async def start(self, count=1):
        response = await self.client.post("start", json=dict(label="Synthetic", count=count))
        self.assertEqual(response.status_code, 200)
        self.client.headers["x-photo-upload"] = response.json()["token"]
        self.box = AESGCM(base64.b64decode(response.json()["key"]))

    async def send(self, index=0):
        nonce = secrets.token_bytes(12)
        return await self.client.post("picture", headers={"x-photo-index": str(index),
            "content-type": "application/octet-stream"},
            content=nonce + self.box.encrypt(nonce, b"example", str(index).encode()))

    async def test_review_is_read_only_and_checks_both_sources(self):
        vault = self.settings.login.vault
        frozen = hashlib.sha256(b"frozen").hexdigest()
        vault.viewer.read = lambda _: ('[{"sha":"' + frozen + '"}]').encode()
        response = await self.client.post("review-key")
        box = AESGCM(base64.b64decode(response.json()["key"]))

        async def review(data):
            nonce = secrets.token_bytes(12)
            return await self.client.post("thumb", content=nonce + box.encrypt(nonce, data, b"thumb"),
                                          headers={"content-type": "application/octet-stream"})

        self.assertTrue((await review(b"frozen")).json()["exists"])
        result = (await review(b"example")).json()
        self.assertFalse(result["exists"])
        self.assertEqual(base64.b64decode(result["jpeg"]), b"thumb")
        self.assertFalse(list(self.root.iterdir()))
        await self.start()
        await self.send()
        await self.client.post("finish")
        self.assertTrue((await review(b"example")).json()["exists"])
        vault.keys = None
        self.assertEqual((await review(b"example")).status_code, 423)

    async def test_unreviewed_change_or_invalid_category_discards_entire_batch(self):
        for bad in [b"0"*64 + b"/photos", hashlib.sha256(b"example").hexdigest().encode() + b"/unknown"]:
            await self.start(2)
            await self.send()
            nonce = secrets.token_bytes(12)
            payload = self.box.encrypt(nonce, bad + b"\\nexample", b"1/review-v1")
            response = await self.client.post("picture", headers={"x-photo-index": "1",
                "content-type": "application/octet-stream", "x-photo-format": "review-v1"},
                content=nonce + payload)
            self.assertEqual(response.status_code, 422)
            self.assertFalse(list((self.root / "photo-increments").iterdir()))

    async def test_publish_only_on_finish_and_skip_retry(self):
        await self.start(2)
        self.assertEqual((await self.send()).json()["processed"], 1)
        self.assertEqual((await self.send(1)).json()["skipped"], 1)
        self.assertEqual(list(self.root.rglob("*.kphoto")), [])
        result = (await self.client.post("finish")).json()
        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["backup"], "pending")
        path, = self.root.rglob("*.kphoto")
        inspect_batch(path, self.settings.login.vault.keys[PHOTO_KEY], path.stem, verify=True)
        receipt, = (await self.client.post("receipts")).json()
        route = receipt["batch"] + "/" + receipt["items"][0] + "/"
        self.assertEqual((await self.client.get(route + "original.jpg")).status_code, 404)
        self.assertEqual((await self.client.get(route + "thumb.jpg")).content, b"thumb")
        await self.start()
        self.assertEqual((await self.send()).json()["skipped"], 1)
        self.assertEqual((await self.client.post("finish")).json()["imported"], 0)
        self.assertEqual(list(self.root.rglob("*.kphoto")), [path])

    async def test_cancel_expire_and_incomplete(self):
        for action in ["cancel", "expire", "finish"]:
            await self.start(2)
            await self.send()
            if action == "expire":
                await self.uploads.expire(self.uploads.job)
            else:
                self.assertEqual((await self.client.post(action)).status_code, 204 if action=="cancel" else 422)
            self.assertIsNone(self.uploads.job)
            self.assertFalse(list((self.root / "photo-increments").iterdir()))

    async def test_unauthorized_tampered_reordered_and_locked(self):
        self.assertEqual((await self.client.post("start", headers={"origin": "https://other.invalid"})).status_code, 403)
        self.settings.herd = False
        self.assertEqual((await self.client.post("start")).status_code, 404)
        self.settings.herd = True
        await self.start()
        self.assertEqual((await self.client.post("cancel", headers={"x-photo-upload":"wrong"})).status_code, 409)
        self.assertEqual((await self.send(1)).status_code, 422)
        await self.start()
        response = await self.client.post("picture", content=b"not encrypted"*4,
            headers={"x-photo-index":"0","content-type":"application/octet-stream"})
        self.assertEqual(response.status_code, 422)
        await self.start()
        await self.send()
        self.settings.login.vault.keys = None
        self.assertEqual((await self.client.post("finish")).status_code, 423)
        self.assertFalse(list(self.root.rglob("*.kphoto")))


if __name__ == "__main__":
    import socket
    import uvicorn
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
        site, uploads, settings = fixture(Path(folder).resolve(), origin, published=True)
        print(origin, flush=True)
        uvicorn.Server(uvicorn.Config(site, log_level="error")).run(sockets=[sock])
        uploads.close()
        settings.login.vault.viewer.close()
