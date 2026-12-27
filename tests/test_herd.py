"""Exercise the authenticated local relay with isolated credentials and viewers."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx


@unittest.skipUnless(importlib.util.find_spec("authlib"), "install requirements-lab.txt")
class HerdTests(unittest.TestCase):
    def test_herd(self):
        subprocess.run([sys.executable, str(Path(__file__).resolve())], check=True,
                       env=dict(PATH=os.environ["PATH"], PYTHONPATH=str(Path.cwd())), timeout=30)


async def check():
    from cryptography.hazmat.primitives.asymmetric import rsa
    from rehearsal import fixture
    from oidc_gateway import create_gateway
    import jwt
    import time
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        signer = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        fixture(root, signer.public_key())
        catalog = root / "library.toml"
        catalog.write_text(catalog.read_text().replace("9101", "9123"))
        os.environ.update(KEEPSAKES_MODE="herd", APP_PORT="19445")
        import app
        cfg = app.settings
        assert cfg.bind == "127.0.0.1" and cfg.cloud and cfg.herd
        edge = create_gateway(app.app, cfg, {"authorization_endpoint": cfg.issuer + "/auth"}, True)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=edge), base_url=cfg.origin) as client:
            for path in ("/", "/saved", "/view/9123/", "/static/session.js", "/auth/check"):
                assert (await client.get(path, headers={"Authorization": "Bearer fake"})).status_code == 401
        now = int(time.time())
        token = jwt.encode(dict(iss=cfg.issuer, aud=cfg.audience, sub="synthetic", email="owner@example.org",
                                email_verified=True, iat=now, exp=now+60), signer, algorithm="RS256")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app), base_url=cfg.origin,
                                     headers={"Authorization": "Bearer " + token, "Origin": cfg.origin}) as client:
            with patch.object(app, "viewer_online", return_value=True):
                page = await client.get("/")
                assert "/view/9123/" in page.text and "session.js" in page.text
            assert (await client.get("/view/9101/")).status_code == 404
            assert (await client.post("/personal", json=dict(port=9123, action="read"))).status_code == 200
            assert (root / "data/personal.sqlite3").is_file()
            assert (await client.get("/auth/check")).status_code == 204


if __name__ == "__main__":
    import asyncio
    asyncio.run(check())
