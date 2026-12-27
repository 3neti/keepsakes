"""Session gateway shared by the local Herd viewer and the HTTPS integration test."""
import secrets
import time
from urllib.parse import urlsplit

import httpx
import jwt
from authlib.integrations.httpx_client import AsyncOAuth2Client
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

COOKIE = "__Host-keepsakes"
FLOW = "__Host-keepsakes-flow"


def retry_sign_in(status=400):
    title = "Sign-in expired" if status == 400 else "We couldn’t verify your sign-in"
    return HTMLResponse(f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · My Keepsakes</title>
<style>
body {{margin:0;background:#f5f3ee;color:#163c38;font:1.05rem/1.6 system-ui}}
main {{max-width:26rem;margin:15vh auto;padding:2rem}}
h1 {{line-height:1.2;font-family:Georgia,serif}}
a {{display:inline-block;padding:.7rem 1.25rem;background:#15564d;color:white;
    border-radius:.5rem;text-decoration:none;font-weight:600}}
a:focus-visible {{outline:3px solid #9f4d14;outline-offset:4px}}
</style>
<main>My Keepsakes<h1>{title}</h1>
<p>Start a fresh sign-in to open your library. If prompted, use the current code from your authenticator.</p>
<a href="/auth/login">Sign in again</a></main></html>""", status_code=status,
        headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"})


def create_gateway(library, settings, metadata, tls):
    origin = settings.origin

    def oauth():
        return AsyncOAuth2Client(settings.audience, redirect_uri=origin + "/auth/callback",
                                 scope="openid email profile", code_challenge_method="S256",
                                 verify=tls, trust_env=False)

    edge = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    pending, sessions = {}, {}

    @edge.middleware("http")
    async def protect(request: Request, call_next):
        if request.headers.get("host") != urlsplit(origin).netloc or (
                request.method == "POST" and request.headers.get("origin") != origin):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @edge.get("/auth/login")
    async def login():
        for handle, entry in list(pending.items()):
            if entry[3] < time.monotonic():
                pending.pop(handle, None)
        for handle, entry in list(sessions.items()):
            if entry[1] <= time.time():
                sessions.pop(handle, None)
        flow, verifier, nonce = secrets.token_urlsafe(), secrets.token_urlsafe(48), secrets.token_urlsafe()
        async with oauth() as client:
            url, state = client.create_authorization_url(metadata["authorization_endpoint"],
                                                         nonce=nonce, code_verifier=verifier)
        pending[flow] = state, verifier, nonce, time.monotonic()+180
        response = RedirectResponse(url, 303)
        response.set_cookie(FLOW, flow, secure=True, httponly=True, samesite="lax", max_age=180)
        return response

    @edge.get("/auth/callback")
    async def callback(request: Request):
        handle = request.cookies.get(FLOW)
        flow = pending.get(handle)
        if not flow or request.query_params.get("state") != flow[0]:
            return retry_sign_in()
        pending.pop(handle)
        code = request.query_params.get("code")
        if flow[3] < time.monotonic() or not code or "error" in request.query_params:
            return retry_sign_in()
        try:
            async with oauth() as client:
                result = await client.fetch_token(metadata["token_endpoint"], grant_type="authorization_code",
                                                  code=code, code_verifier=flow[1])
            token = result["id_token"]
            claims = jwt.decode(token, settings.key, algorithms=["RS256"], audience=settings.audience,
                                issuer=settings.issuer, options={"require": ["nonce", "exp", "sub", "iat"]})
            if claims["nonce"] != flow[2] or not settings.authorized("Bearer " + token):
                return Response("Access denied", status_code=403)
        except Exception:
            return retry_sign_in(403)
        sessions.pop(request.cookies.get(COOKIE), None)
        sid = secrets.token_urlsafe()
        sessions[sid] = (token, claims["exp"])
        response = RedirectResponse("/", 303)
        response.delete_cookie(FLOW, secure=True, httponly=True)
        response.set_cookie(COOKIE, sid, secure=True, httponly=True, samesite="lax",
                            max_age=max(0, int(claims["exp"]-time.time())))
        return response

    @edge.post("/auth/logout")
    async def logout(request: Request):
        active = sessions.pop(request.cookies.get(COOKIE), None)
        if active:
            token = active[0]
            async with httpx.AsyncClient(verify=tls, trust_env=False) as client:
                result = await client.post(metadata["end_session_endpoint"],
                                           data={"id_token_hint": token, "client_id": settings.audience})
                if not result.is_success:
                    return Response(status_code=502)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True)
        return response

    async def forward(scope, receive, send):
        if scope["type"] != "http":
            return
        request = Request(scope)
        active = sessions.get(request.cookies.get(COOKIE))
        if not active or active[1] <= time.time():
            if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
                result = RedirectResponse("/auth/login", 303)
            else:
                result = Response(status_code=401)
            return await result(scope, receive, send)
        if settings.herd and request.url.path in {"/view/9101/", "/view/9101"}:
            return await RedirectResponse("/", 303)(scope, receive, send)
        allowed = {b"host", b"content-type", b"content-length", b"origin", b"range",
                   b"sec-fetch-site", b"sec-fetch-mode", b"accept"}
        headers = [(k, v) for k, v in scope["headers"] if k in allowed]
        headers.append((b"authorization", b"Bearer " + active[0].encode("ascii")))
        await library(dict(scope, headers=headers, scheme="https"), receive, send)

    edge.mount("/", forward)
    return edge
