"""Run the synthetic application in a separate interpreter from local settings."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import httpx


@unittest.skipUnless(importlib.util.find_spec("jwt"), "install requirements-cloud.txt")
class GatewayTests(unittest.TestCase):
    def test_session_lifecycle(self):
        subprocess.run([sys.executable, str(Path(__file__).resolve())], check=True,
                       env=dict(PATH=os.environ["PATH"], PYTHONPATH=str(Path.cwd())), timeout=30)


async def lifecycle():
    from rehearsal import COOKIE, ORIGIN, create_gateway
    with tempfile.TemporaryDirectory() as directory:
        transport = httpx.ASGITransport(app=create_gateway(Path(directory)))
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as client:
            post = client.post
            get = client.get
            headers = {"Origin": ORIGIN}
            assert (await get("/", headers={"Accept": "text/html"})).headers["location"] == "/auth/login"
            assert (await get("/auth/login")).headers["referrer-policy"] == "same-origin"
            assert (await post("/auth/owner", headers={"Origin": "null"})).status_code == 403
            assert (await post("/auth/guest", headers=headers)).status_code == 303
            assert (await get("/")).status_code == 403
            assert (await post("/auth/owner", headers=headers)).status_code == 303
            old = client.cookies[COOKIE]
            assert (await get("/auth/check")).status_code == 204
            for page in ("/", "/saved", "/view/9101/"):
                response = await get(page)
                assert "session.js" in response.text
                assert "no-store" in response.headers["cache-control"]
                assert response.headers["referrer-policy"] == "same-origin"
            edit = dict(action="save", port=9101, favorite=True)
            assert (await post("/personal", json=edit, headers=headers)).json()["favorite"]
            assert (await post("/auth/logout")).status_code == 403
            assert (await post("/auth/logout", headers=headers)).status_code == 303
            assert COOKIE not in client.cookies
            client.cookies.set(COOKIE, old)
            for page in ("/", "/saved", "/view/9101/", "/auth/check", "/static/session.js"):
                assert (await get(page)).status_code == 401
            assert (await post("/personal", headers=headers, json=edit)).status_code == 401
            client.cookies.clear()
            await post("/auth/owner", headers=headers)
            assert client.cookies[COOKIE] != old
            assert (await post("/personal", json={"action": "list"}, headers=headers)).json()[0]["favorite"]


if __name__ == "__main__":
    import asyncio
    asyncio.run(lifecycle())
