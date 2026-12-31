"""Use only synthetic credentials and an isolated identity directory."""
import importlib.util
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest

import httpx


@unittest.skipUnless(importlib.util.find_spec("pyotp"), "install requirements-lab.txt")
class LoginTests(unittest.TestCase):
    def test_private_library(self):
        subprocess.run([sys.executable, str(Path(__file__).resolve())], check=True,
                       env=dict(PATH=os.environ["PATH"], PYTHONPATH=str(Path.cwd())), timeout=45)


async def check():
    import pyotp
    from builtin_auth import COOKIE, Login, enroll
    from settings import Settings
    origin = "https://library.example.org"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        folder = root / "identity/builtin"
        (root / "library.toml").write_text("collection=[]")
        email, password = "owner@example.org", secrets.token_urlsafe(24)
        seed, recovery = pyotp.random_base32(), secrets.token_hex(16)
        enroll(folder, email, password, seed, 0, [recovery])
        raw = (folder / "auth.sqlite").read_bytes()
        assert all(value.encode() not in raw for value in (seed, recovery, password))
        os.environ.update(KEEPSAKES_MODE="herd", APP_URL=origin, KEEPSAKES_DATA_DIR=str(root),
                          KEEPSAKES_CATALOG=str(root / "library.toml"), AUTH_PROVIDER="builtin", AUTH_MFA_ENABLED="true")
        for invalid in ({"APP_BIND":"0.0.0.0"}, {"KEEPSAKES_MODE":"cloud"}, {"AUTH_ENABLED":"false"}):
            with unittest.TestCase().assertRaises(ValueError):
                Settings({**os.environ, **invalid})
        import app
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app), base_url=origin) as client:
            for path in ("/", "/people", "/albums", "/timeline", "/calendar", "/map", "/places", "/stories", "/saved", "/auth/check", "/view/8772/", "/static/session.js"):
                assert (await client.get(path, headers={"Authorization":"Bearer fake"})).status_code == 401
            assert (await client.get("/", headers={"Accept":"text/html"})).headers["location"] == "/auth/login"
            form = await client.get("/auth/login")
            assert 'type="password"' in form.text and "no-store" in form.headers["cache-control"]
            assert form.headers["referrer-policy"] == "same-origin"
            for origin_value in ("null", "https://other.example.org"):
                denied = await client.post("/auth/login", headers={"Origin": origin_value})
                assert denied.status_code == 403
            assert "one-time-code" not in form.text
            data = dict(email=email, password=password)
            assert (await client.post("/auth/login", data=data)).status_code == 403
            client.headers["origin"] = origin
            async def login(**changes):
                return await client.post("/auth/login", data={**data, **changes})
            async def verify(code):
                result = await client.post("/auth/login", data=dict(action="verify", code=code))
                if result.headers.get("location") == "/auth/login?retry=1":
                    result = await client.get(result.headers["location"])
                    assert "Incorrect, expired or already used code" in result.text
                return result

            assert (await login(password="wrong")).status_code == 401
            wrong = await login(email="other@example.org")
            assert wrong.status_code == 401 and "Incorrect email, username or password" in wrong.text
            assert (await verify(recovery)).status_code == 401
            first = await login(email="owner")
            assert first.status_code == 303 and first.headers["location"] == "/auth/login"
            assert (await client.get("/auth/check")).status_code == 401
            modal = await client.get("/auth/login")
            assert "<dialog" in modal.text and "one-time-code" in modal.text
            assert "nonce-" in modal.headers["content-security-policy"]
            assert (await client.post("/auth/login", data={"action":"cancel"})).status_code == 200
            assert (await verify(recovery)).status_code == 401
            await login()
            with app.settings.login.connect() as db, db:
                db.execute("UPDATE challenges SET expires=0")
            assert (await verify(recovery)).status_code == 401
            await login(email=" " + email.upper() + " ")
            with app.settings.login.connect() as db, db:
                deadline = db.execute("SELECT expires FROM challenges").fetchone()[0]
            retry = await verify("invalid")
            assert retry.status_code == 200 and str(deadline) in retry.text
            assert str(deadline) in (await client.get("/auth/login")).text
            assert (await client.get("/auth/check")).status_code == 401
            otp = pyotp.TOTP(seed).now()
            success = await verify(otp[:3] + "\u202f" + otp[3:] + " ")
            assert success.status_code == 303 and success.headers["location"] == "/"
            assert "HttpOnly" in success.headers["set-cookie"] and "Secure" in success.headers["set-cookie"]
            token = client.cookies[COOKIE]
            assert Login(folder).active(token)
            assert (await client.get("/auth/check")).status_code == 204
            home = await client.get("/")
            assert home.status_code == 200 and home.headers["referrer-policy"] == "no-referrer"
            manual = app.settings.data / "handbook/site"
            manual.mkdir(parents=True)
            (manual / "index.html").write_text("<html><head></head><body>Field guide</body></html>")
            guide = await client.get("/manual/")
            assert guide.status_code == 200 and "/static/session.js" in guide.text
            assert "img-src 'self' data:" in guide.headers["content-security-policy"]
            assert "no-store" in guide.headers["cache-control"]
            scope = home.text.split('data-tray-scope="')[1].split('"')[0]
            assert len(scope) == 64 and token not in home.text
            assert scope in (await client.get("/timeline")).text
            from library_lock import MEDIA, seal
            vault = folder.parent / "library-lock"
            vault.mkdir()
            phrase = secrets.token_urlsafe(24)
            file = vault / "media.vault"
            file.write_bytes(seal(phrase, dict.fromkeys(MEDIA, "synthetic")))
            file.chmod(0o600)
            app.settings.login = Login(folder)
            assert (await client.get("/manual/")).status_code == 200
            for path in ("/", "/saved", "/auth/check", "/view/8772/", "/view/8775/"):
                assert (await client.get(path)).status_code == 423
            assert (await client.get("/", headers={"Accept":"text/html"})).headers["location"] == "/auth/unlock"
            assert (await client.post("/auth/unlock", data={"phrase":"wrong"})).status_code == 403
            assert (await client.post("/auth/unlock", headers={"Origin":"null"}, data={"phrase":phrase})).status_code == 403
            assert (await client.post("/auth/unlock", data={"phrase":phrase})).status_code == 303
            assert (await client.get("/")).status_code == 200
            assert (await client.get("/auth/check")).headers["X-Library-Lock"] == "enabled"
            assert (await client.post("/auth/lock")).status_code == 204
            from viewer_cache import write_cache
            marker = vault / 'viewer.required'
            marker.touch()
            cache = vault / 'viewer.cache'
            assert (await client.post("/auth/unlock", data={"phrase":phrase})).status_code == 503
            assert (await client.get("/")).status_code == 423
            cache.write_bytes(b'broken')
            cache.chmod(0o600)
            assert (await client.post("/auth/unlock", data={"phrase":phrase})).status_code == 503
            cache.unlink()
            catalog = b'[[collection]]\nport=8775\ntitle="Test site"\nlabel="Example"\ndescription="Test"\nindex="demo/paths.json"\nsearch="demo/site/search/search_index.json"\nherd_site=true\n'
            write_cache(cache, dict.fromkeys(MEDIA, "synthetic"), [
                ("library.toml", catalog), ("demo/paths.json", b"{}"),
                ("demo/site/index.html", b"<html><head></head><body>Secret example</body></html>"),
                ("demo/site/search/search_index.json", b'{"docs":[{"location":"index.html","title":"Secret","text":"example"}]}'),
                ("demo/site/test.png", b"synthetic-image")])
            cache.chmod(0o600)
            assert (await client.post("/auth/unlock", data={"phrase":phrase})).status_code == 303
            assert "Test site" in (await client.get("/")).text
            assert "Secret example" in (await client.get("/view/8775/")).text
            assert (await client.get("/view/8775/test.png")).content == b"synthetic-image"
            viewer = app.settings.login.vault.viewer
            assert (await client.post("/search", json={"query":"Secret"})).json()["total"] == 1
            assert viewer.search.db is not None
            assert (await client.post("/auth/lock")).status_code == 204
            assert viewer.search.db is None and viewer.box is None
            cache.unlink()
            marker.unlink()
            assert (await client.get("/")).status_code == 423
            assert (await client.post("/auth/unlock", data={"phrase":phrase})).status_code == 303
            assert (await client.post("/auth/logout")).status_code == 204
            assert app.settings.login.vault.keys is None
            file.unlink()
            vault.rmdir()
            app.settings.login = Login(folder)
            assert not Login(folder).active(token)
            page = await client.get("/auth/login")
            assert 'href="/manual/">Help &amp; User Manual' in page.text
            guide = await client.get("/manual/")
            assert guide.status_code == 200 and "Field guide" in guide.text
            assert "/static/session.js" not in guide.text
            assert "no-store" in guide.headers["cache-control"]
            assert "img-src 'self' data:" in guide.headers["content-security-policy"]
            (manual / "Field-Guide.pdf").write_bytes(b"guide")
            assert (await client.get("/manual/Field-Guide.pdf")).content == b"guide"
            (manual.parent / "PRIVATE-LOCATOR.html").write_text("private")
            for path in ("PRIVATE-LOCATOR.html", "%2e%2e/PRIVATE-LOCATOR.html"):
                assert (await client.get("/manual/" + path)).status_code == 404
            for path in ("/", "/saved", "/view/9101/", "/static/session.js", "/manual-other"):
                assert (await client.get(path)).status_code == 401
            assert (await client.post("/manual/")).status_code == 401
            await login()
            assert (await verify(otp)).status_code == 200
            assert (await verify(recovery)).status_code == 303
            assert scope not in (await client.get("/")).text
            Login(folder).revoke()
            assert (await client.get("/auth/check")).status_code == 401
            await login()
            for _ in range(4):
                assert (await verify(recovery)).status_code == 200
            assert (await verify(recovery)).status_code == 429
            assert (await login()).status_code == 429
            with app.settings.login.connect() as db, db:
                assert db.execute("SELECT count(*) FROM challenges").fetchone()[0] == 0
                db.execute("UPDATE code_failures SET at=0")
            for _ in range(5):
                assert (await login(password="wrong")).status_code == 401
            assert (await login()).status_code == 429
            local = {**os.environ, "AUTH_MFA_ENABLED":"false", "AUTH_SESSION_DAYS":"30"}
            with unittest.TestCase().assertRaises(ValueError):
                Settings(local)
            local["APP_URL"] = "https://keepsakes.test"
            app.settings = Settings(local)
            with app.settings.login.connect() as db, db:
                db.execute("UPDATE attempts SET at=0")
            client.base_url = local["APP_URL"]
            client.headers["origin"] = local["APP_URL"]
            form = await client.get("/auth/login")
            assert "Email or username" in form.text and "one-time-code" not in form.text
            for name in (email, "owner"):
                credentials = dict(email=name, password=password)
                assert (await client.post("/auth/login", data=dict(credentials, password="bad"))).status_code == 401
                result = await client.post("/auth/login", data=credentials)
                assert result.status_code == 303 and "Max-Age=2592000" in result.headers["set-cookie"]
                assert (await client.get("/auth/check")).status_code == 204
                assert not Login(folder).active(result.cookies[COOKIE])
                assert (await client.post("/auth/logout")).status_code == 204
                assert (await client.get("/auth/check")).status_code == 401


if __name__ == "__main__":
    import asyncio
    asyncio.run(check())
