"""Synthetic cloud acceptance tests, including a real server on loopback."""
import importlib.util
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import httpx

from settings import Settings, environment


class SettingsTests(unittest.TestCase):
    def test_dotenv_precedence(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {}, clear=True):
            path = Path(folder) / ".env"
            path.write_text('APP_NAME="Example Library"\nAPP_PORT=9001\n')
            result = Settings(environment(path))
            self.assertEqual(result.name, "Example Library")
            self.assertEqual(result.origin, "http://127.0.0.1:9001")
            os.environ["APP_PORT"] = "9002"
            self.assertEqual(Settings(environment(path)).port, 9002)

    def test_worker_requires_explicit_opt_in(self):
        import backup_worker
        with patch.object(backup_worker, "environment", return_value={}), patch.object(backup_worker.os, "umask"):
            with self.assertRaises(SystemExit):
                backup_worker.main()

    def test_worker_uses_dedicated_settings(self):
        import backup_worker
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "personal.sqlite3").touch()
            env = dict(BACKUP_ENABLED="true", BACKUP_INTERVAL_MINUTES="15",
                       KEEPSAKES_DATA_DIR=folder, BACKUP_IDENTITY_FILE="identity",
                       BACKUP_CREDENTIALS_FILE="writer", BACKUP_REGION="abc1",
                       BACKUP_BUCKET="example")
            with (patch.object(backup_worker, "environment", return_value=env),
                  patch.object(backup_worker, "spaces") as spaces,
                  patch.object(backup_worker, "sync", return_value="unchanged") as sync,
                  patch.object(backup_worker.os, "umask"),
                  patch.object(backup_worker.time, "sleep", side_effect=KeyboardInterrupt) as sleep,
                  self.assertRaises(KeyboardInterrupt)):
                backup_worker.main()
            spaces.assert_called_once_with(Path("writer"), "abc1")
            sync.assert_called_once_with(root.resolve(), Path("identity"), spaces.return_value, "example")
            sleep.assert_called_once_with(900)

    def test_closed_defaults(self):
        for env in ({"KEEPSAKES_MODE": "invalid"}, {"APP_ENV": "production"},
                    {"KEEPSAKES_MODE": "cloud"}, {"KEEPSAKES_MODE": "cloud",
                    "APP_URL": "https://example.org", "AUTH_ENABLED": "false"}):
            with self.assertRaises(ValueError):
                Settings(env)


@unittest.skipUnless(importlib.util.find_spec("jwt"), "install requirements-cloud.txt")
class CloudTests(unittest.TestCase):
    def setUp(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = self.root = Path(directory.name)
        (root / "site/search").mkdir(parents=True)
        (root / "site/index.html").write_text("<head></head><main>Sample</main>")
        (root / "site/search/search_index.json").write_text(
            '{"docs":[{"location":"","title":"Sample","text":"Test"}]}')
        (root / "site/escape.txt").symlink_to(root / "library.toml")
        (root / "data").mkdir()
        (root / "objects").mkdir()
        (root / "library.toml").write_text("""[[collection]]
title="Sample"
label="Album"
description="Synthetic"
port=9101
index="mapping.json"
search="site/search/search_index.json"
manifest="index.json"
objects="objects"
key_file="sample.agekey"
presentation={layout="standard", widgets=["saved"]}
""")
        identity = root / "sample.agekey"
        subprocess.run(["age-keygen", "-o", identity], check=True, stderr=subprocess.DEVNULL)
        recipient = subprocess.check_output(["age-keygen", "-y", identity]).strip()
        raw = b"synthetic media"
        item = "a" * 32
        self.object = root / "objects" / (item + ".age")
        subprocess.run(["age", "-r", recipient, "-o", self.object], input=raw, check=True)
        (root / "mapping.json").write_text(json.dumps({"/example.jpg": item}))
        (root / "index.json").write_text(json.dumps({item: dict(
            mime="image/jpeg", encrypted=self.object.stat().st_size,
            sha=hashlib.sha256(raw).hexdigest())}))
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        (root / "issuer.pem").write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.origin = "https://library.example.org"
        self.env = dict(PATH=os.environ["PATH"], KEEPSAKES_MODE="cloud", APP_URL=self.origin,
                        APP_PORT=str(port), APP_BIND="127.0.0.1", KEEPSAKES_DATA_DIR=str(root / "data"),
                        KEEPSAKES_CATALOG=str(root / "library.toml"), MEDIA_KEYS_DIR=str(root),
                        AUTH_ALLOWED_EMAILS="owner@example.org", OIDC_ISSUER="https://issuer.example.org",
                        OIDC_AUDIENCE="library", OIDC_PUBLIC_KEY_FILE=str(root / "issuer.pem"))
        now = int(time.time())

        def headers(**kwargs):
            claims = dict(iss=self.env["OIDC_ISSUER"], aud="library", sub="owner",
                          email="owner@example.org", email_verified=True, exp=now+300, iat=now)
            claims.update(kwargs)
            return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}
        self.headers = headers
        self.client = self.enterContext(httpx.Client(base_url=f"http://127.0.0.1:{port}",
            headers={"Host": "library.example.org", "Origin": self.origin}, trust_env=False))

    def start(self):
        process = subprocess.Popen([sys.executable, "app.py"], env=self.env)
        self.addCleanup(self.stop, process)
        for _ in range(100):
            if process.poll() is not None:
                self.fail("Startup failed")
            try:
                self.assertEqual(self.client.get("/").status_code, 401)
                return process
            except httpx.ConnectError:
                time.sleep(.05)
        self.fail("Startup timed out")

    def stop(self, process):
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)

    def test_remote_cache(self):
        from cloud_view import Collection
        import tomllib
        cfg = Settings(self.env)
        cfg.remote = Mock()
        cfg.bucket = "sample"
        cfg.limit = 1024 * 1024
        cfg.remote.get_object.return_value = {"Body": io.BytesIO(self.object.read_bytes())}
        card = tomllib.loads(cfg.catalog.read_text())["collection"][0]
        collection = Collection(cfg, dict(card, identity=card["index"]))
        for _ in range(2):
            self.assertEqual(collection.media(self.object.stem)[0], b"synthetic media")
        cfg.remote.get_object.assert_called_once_with(Bucket="sample", Key=self.object.name)
        cache = cfg.data / "media-cache" / self.object.name
        self.assertEqual(cache.read_bytes(), self.object.read_bytes())
        cache.write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            collection.media(self.object.stem)
        self.assertFalse(cache.exists())

    def test_cloud(self):
        proc = self.start()
        get = self.client.get
        for path in ["/manual/", "/manual/Field-Guide.pdf", "/people", "/albums", "/timeline", "/calendar", "/map", "/places", "/stories", "/saved", "/static/library.js", "/view/9101/example.jpg"]:
            self.assertEqual(get(path).status_code, 401)
        for bad in [dict(email_verified=False), dict(email="other@example.org"),
                    dict(exp=1), dict(aud="other"), dict(iss="https://other.example.org")]:
            self.assertEqual(get("/", headers=self.headers(**bad)).status_code, 401)
        auth = self.headers()
        self.assertEqual(get("/", headers={**auth, "Host": "wrong.example.org"}).status_code, 403)
        self.assertIn("Sample", get("/", headers=auth).text)
        page = get("/view/9101/", headers=auth).text
        self.assertIn("personal.js", page)
        self.assertNotIn("gallery.js", page)
        self.assertNotIn("sample.agekey", page)
        self.assertEqual(get("/view/9101/escape.txt", headers=auth).status_code, 404)
        url = "/view/9101/example.jpg"
        response = get(url, headers={**auth, "Range": "bytes=0-2"})
        self.assertEqual((response.status_code, response.content), (206, b"syn"))
        self.assertIn("no-store", response.headers["cache-control"])
        self.object.write_bytes(b"corrupt")
        self.assertEqual(get(url, headers=auth).status_code, 503)
        post = self.client.post
        self.assertEqual(post("/search", json={"query": "Sample"}, headers=auth).json()["total"], 1)
        edit = dict(action="save", port=9101, favorite=True)
        self.assertEqual(post("/personal", json=edit, headers={**auth, "Origin": "null"}).status_code, 403)
        self.assertTrue(post("/personal", json=edit, headers=auth).json()["favorite"])
        self.assertTrue((self.root / "data/personal.sqlite3").is_file())
        self.stop(proc)
        self.start()
        self.assertTrue(post("/personal", json={"action":"list"}, headers=auth).json()[0]["favorite"])
