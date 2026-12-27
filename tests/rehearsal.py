"""Synthetic Docker-only identity gateway. Never use for real authentication."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time

import httpx
import jwt
import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

HOST = "127.0.0.1:8791"
ORIGIN = "http://" + HOST
INTERNAL = "https://rehearsal.example.org"
ISSUER = "https://issuer.example.org"
COOKIE = "keepsakes_rehearsal"
OWNER = "owner@example.org"


def fixture(root, public_key):
    site = root / "album/site"
    (site / "search").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "album/paths.json").write_text("{}")
    (site / "index.html").write_text("""<!doctype html><html lang="en"><head>
<title>Coastal notebook</title></head><body><main>
<h1>Coastal notebook</h1><p>Sample entry 01 · Morning tide</p>
<p>Two herons crossed the bay at sunrise.</p></main></body></html>""")
    (site / "search/search_index.json").write_text(json.dumps({"docs": [
        dict(location="", title="Coastal notebook", text="Two herons crossed the bay at sunrise.")
    ]}))
    (root / "library.toml").write_text("""[[collection]]
title="Coastal notebook"
label="Synthetic collection"
description="A fictional field journal for the login rehearsal."
port=9101
index="album/paths.json"
search="album/site/search/search_index.json"
""")
    (root / "issuer.pem").write_bytes(public_key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    os.environ.update(KEEPSAKES_MODE="cloud", APP_URL=INTERNAL, APP_NAME="Keepsakes rehearsal",
                      KEEPSAKES_DATA_DIR=str(root / "data"), KEEPSAKES_CATALOG=str(root / "library.toml"),
                      OIDC_ISSUER=ISSUER, OIDC_AUDIENCE="rehearsal", AUTH_ALLOWED_EMAILS=OWNER,
                      OIDC_PUBLIC_KEY_FILE=str(root / "issuer.pem"), STORAGE_DRIVER="local")


def create_gateway(root):
    if "app" in sys.modules:
        raise RuntimeError("Run in an isolated process")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    fixture(root, key.public_key())
    from app import app as library

    gateway = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    sessions = {}

    @gateway.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host") != HOST or (
                request.method == "POST" and request.headers.get("origin") != ORIGIN):
            return Response("Request origin rejected", status_code=403, media_type="text/plain")
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    @gateway.get("/auth/login")
    async def login():
        return HTMLResponse("""<!doctype html><html lang="en"><title>Keepsakes rehearsal</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{background:#f8f7f1;color:#214e40;font:17px/1.5 system-ui}
main{max-width:420px;margin:12vh auto;padding:36px;background:white;border-radius:20px}
h1{font:36px Georgia}button{font:inherit;color:white;background:#214e40;border:none;
padding:12px;width:100%;border-radius:10px;margin-top:12px;cursor:pointer}
form+form button{background:#efeee8;color:#214e40}</style>
<main><small>LOCAL REHEARSAL</small><h1>My Keepsakes</h1>
<p>Choose a simulated identity. This library contains fictional entries only.</p>
<form method="post" action="/auth/owner"><button>Sign in as owner</button></form>
<form method="post" action="/auth/guest"><button>Try a guest account</button></form></main></html>""")

    @gateway.post("/auth/{action}")
    async def change(action: str, request: Request):
        if action not in ("owner", "guest", "logout"):
            return Response(status_code=404)
        sessions.pop(request.cookies.get(COOKIE), None)
        if action == "logout":
            result = RedirectResponse("/auth/login", 303)
            result.delete_cookie(COOKIE, httponly=True, samesite="strict")
            return result
        now = int(time.time())
        email = OWNER if action == "owner" else "guest@example.org"
        token = jwt.encode(dict(iss=ISSUER, aud="rehearsal", sub=action, email=email,
                                email_verified=True, iat=now, exp=now+600), key, algorithm="RS256")
        sid = secrets.token_urlsafe()
        sessions[sid] = (token, now+600)
        result = RedirectResponse("/", 303)
        result.set_cookie(COOKIE, sid, max_age=600, httponly=True, samesite="strict")
        return result

    @gateway.api_route("/{path:path}", methods=["GET", "HEAD", "POST"])
    async def forward(path: str, request: Request):
        sid = request.cookies.get(COOKIE)
        session = sessions.get(sid)
        if not session or session[1] <= time.time():
            sessions.pop(sid, None)
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                return RedirectResponse("/auth/login", 303)
            return Response(status_code=401)
        headers = {k: v for k, v in request.headers.items() if k in
                   {"content-type", "range", "sec-fetch-site", "sec-fetch-mode", "accept"}}
        headers["authorization"] = "Bearer " + session[0]
        if request.method == "POST":
            headers["origin"] = INTERNAL
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=library)) as client:
            result = await client.request(request.method, INTERNAL + request.url.path,
                                          headers=headers, content=await request.body())
        if result.status_code == 401:
            sessions.pop(sid, None)
            return HTMLResponse('<h1>Access denied</h1><a href="/auth/login">Back to sign in</a>', 403)
        return Response(result.content, result.status_code, headers=dict(result.headers))

    return gateway


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        uvicorn.run(create_gateway(Path(temp)), host="0.0.0.0", port=8791,
                    access_log=False, proxy_headers=False)
