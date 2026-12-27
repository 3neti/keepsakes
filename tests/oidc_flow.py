"""Isolated, local HTTPS test client for disposable Keycloak accounts only."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import uvicorn
from oidc_gateway import COOKIE, create_gateway
from bs4 import BeautifulSoup

from identity_lab import CALLBACK, CLIENT, HERD, ISSUER, ORIGIN, provider
from rehearsal import fixture

def require(condition, message):
    if not condition:
        raise RuntimeError(message)


async def gateway(root, metadata, tls):
    async with httpx.AsyncClient(verify=tls, trust_env=False) as client:
        keys = (await client.get(metadata["jwks_uri"])).json()["keys"]
    signing = next(k for k in keys if k["use"] == "sig" and k["alg"] == "RS256")
    public = jwt.PyJWK.from_dict(signing).key
    fixture(root, public)
    os.environ.update(APP_URL=ORIGIN, OIDC_ISSUER=ISSUER)
    from app import app as library, settings

    return create_gateway(library, settings, metadata, tls)


@asynccontextmanager
async def serve(root, metadata, tls):
    edge = await gateway(root, metadata, tls)
    certificates = {} if HERD else dict(ssl_keyfile=str(root / "tls.key"), ssl_certfile=str(root / "tls.pem"))
    server = uvicorn.Server(uvicorn.Config(
        edge, host="127.0.0.1", port=19444 if HERD else 29444, **certificates,
        access_log=False, proxy_headers=False, log_level="warning"))
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        require(server.started, "Gateway did not start")
        yield
    finally:
        server.should_exit = True
        await task


def form(page, field):
    doc = BeautifulSoup(page.content, "html.parser")
    control = doc.find("input", attrs={"name": field})
    require(control is not None, "Expected " + field + " challenge, got " + str(page.status_code))
    action = control.find_parent("form")["action"]
    require(action.startswith(ISSUER + "/login-actions/"), "Unexpected form destination")
    return action


async def interactive(root, accounts, tls, metadata):
    async with serve(root, metadata, tls):
        path = Path.home() / "InstanceKeepsakes" / "herd-lab"
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise RuntimeError("Expected a private lab directory")
        with tempfile.NamedTemporaryFile(mode="w", prefix="owner-", suffix=".txt", dir=path) as note:
            note.write("Temporary Keepsakes rehearsal only\nUser: owner\nPassword: "
                       + accounts["owner"][0] + "\nEnroll a disposable authenticator entry at first login.\n")
            note.flush()
            print(f"Ready at {ORIGIN}. Temporary credentials in {note.name}", flush=True)
            print("Ctrl+C ends the rehearsal and removes the temporary account.", flush=True)
            await asyncio.Event().wait()


async def exercise(root, accounts, tls, metadata):
    async with serve(root, metadata, tls):
        for name in ("guest", "owner"):
            async with httpx.AsyncClient(verify=tls, trust_env=False, base_url=ORIGIN) as client:
                require((await client.get("/")).status_code == 401, "Missing sign-in requirement")
                landing = await client.get("/", headers={"Accept": "text/html"})
                require(landing.status_code == 303 and landing.headers["location"] == "/auth/login",
                        "Expected browser sign-in redirect")
                initial = await client.get("/auth/login")
                url = initial.headers["location"]
                require(url.startswith(metadata["authorization_endpoint"] + "?"), "Unexpected login URL")
                require("code_challenge_method=S256" in url, "PKCE not requested")
                page = await client.get(url)
                password, otp = accounts[name]
                challenge = await client.post(form(page, "password"), data=dict(username=name, password=password))
                otp_url = form(challenge, "otp")
                if name == "guest":
                    now = time.time()
                    valid = {otp.at(now + offset * 30) for offset in range(-2, 3)}
                    wrong = next(f"{i:06d}" for i in range(6) if f"{i:06d}" not in valid)
                    rejected = await client.post(otp_url, data={"otp": wrong})
                    otp_url = form(rejected, "otp")
                    print("Incorrect OTP rejected", flush=True)
                authenticated = await client.post(otp_url, data={"otp": otp.now()})
                redirect = authenticated.headers.get("location", "")
                require(redirect.startswith(CALLBACK + "?"), "Expected authorization code after MFA")
                result = await client.get(redirect)
                if name == "guest":
                    require(result.status_code == 403 and COOKIE not in client.cookies, "Guest accepted")
                    print("Guest authenticated with MFA and denied by allowlist", flush=True)
                    continue
                require(result.status_code == 303, "Owner callback failed")
                require((await client.get(redirect)).status_code == 400, "Callback reused")
                require((await client.get("/auth/check")).status_code == 204, "Session check failed")
                require("Coastal notebook" in (await client.get("/")).text, "Library unavailable")
                require("herons" in (await client.get("/view/9101/")).text, "Notebook unavailable")
                print("Owner MFA, callback, session and notebook verified", flush=True)
                silent_url = (await client.get("/auth/login")).headers["location"] + "&prompt=none"
                before = (await client.get(silent_url)).headers.get("location", "")
                require(before.startswith(CALLBACK + "?") and "code" in parse_qs(urlsplit(before).query),
                        "Could not establish active provider SSO")
                print("Active SSO before logout verified", flush=True)
                old = client.cookies[COOKIE]
                result = await client.post("/auth/logout", headers={"Origin": ORIGIN})
                require(result.status_code == 204 and COOKIE not in client.cookies, "Sign out failed")
                revoked = await client.get("/saved", headers={"Cookie": COOKIE + "=" + old})
                require(revoked.status_code == 401, "Session still valid")
                silent = await client.get((await client.get("/auth/login")).headers["location"] + "&prompt=none")
                location = silent.headers.get("location", "")
                require(location.startswith(CALLBACK + "?") and
                        parse_qs(urlsplit(location).query).get("error") == ["login_required"],
                        "Provider session still active or silent login inconclusive")
                print("Local revocation and Keycloak SSO logout verified", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="Interactive synthetic Herd rehearsal")
    options = parser.parse_args()
    if options.serve and not HERD:
        parser.error("--serve requires KEEPSAKES_HERD_LAB=1")
    os.umask(0o077)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        try:
            with provider(root, interactive=options.serve) as args:
                run = interactive if options.serve else exercise
                asyncio.run(run(root, *args))
        except KeyboardInterrupt:
            print("Rehearsal stopped.")
