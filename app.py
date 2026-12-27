"""A loopback-only shelf of independently running local collections."""
import atexit
import asyncio
import json
import os
import re
import sqlite3
import tomllib
from http.client import HTTPConnection, HTTPException
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from fastapi import Response
from personal import Edit, personal
from library_search import LibrarySearch

search_index = LibrarySearch()
atexit.register(search_index.close)
BASE = Path(__file__).resolve().parent
CATALOG = Path(os.environ.get("KEEPSAKES_CATALOG", Path.home() / "InstanceKeepsakes/library.toml"))
HOST = "127.0.0.1"
PORT = 8780
templates = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape())
app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.middleware("http")
async def private(request: Request, call_next):
    if (request.headers.get("host") != f"{HOST}:{PORT}" or
            request.headers.get("sec-fetch-site", "none") not in {"same-origin", "none"}):
        return PlainTextResponse("Local access only", status_code=403)
    response = await call_next(request)
    if not request.url.path.startswith("/view/"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'"
        )
    response.headers.update({
        "Cache-Control": "private, no-store",
        "Referrer-Policy": "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Content-Type-Options": "nosniff",
    })
    return response


def viewer_online(port):
    client = HTTPConnection(HOST, port, timeout=1)
    try:
        client.request("GET", "/")
        response = client.getresponse()
        return response.status == 200 and "text/html" in response.getheader("Content-Type", "")
    except (OSError, HTTPException):
        return False
    finally:
        client.close()


def read_catalog(path, *, counts=True):
    cards = []
    if not path.exists():
        return cards
    config = tomllib.loads(path.read_text())
    for row in config["collection"]:
        port = row["port"]
        if type(port) is not int or port == PORT or not 1024 <= port <= 65535:
            raise ValueError("Invalid viewer port")
        links = row.get("links", {})
        if not all(re.fullmatch(r"[a-zA-Z0-9_-]+", slug) for slug in links.values()):
            raise ValueError("Invalid section")
        count = None
        try:
            source = (path.parent / row["index"]).resolve()
            if counts and source.is_relative_to(path.parent.resolve()) and source.suffix == ".json":
                mapping = json.loads(source.read_text())
                count = len({value for key, value in mapping.items()
                             if key.startswith(row.get("prefix", ""))})
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        cards.append(dict(identity=row["index"], title=row["title"], description=row["description"],
                          label=row["label"], links=links, count=count,
                          search=row.get("search"), gateway=row.get("gateway"),
                          python=row.get("python"), args=row.get("args", []),
                          port=port, url=f"/view/{port}/"))
    return cards


@app.get("/", response_class=HTMLResponse)
async def library():
    try:
        cards = read_catalog(CATALOG)
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return PlainTextResponse("Check your local library.toml configuration.", status_code=503)
    statuses = await asyncio.gather(*(asyncio.to_thread(viewer_online, c["port"]) for c in cards))
    for card, online in zip(cards, statuses):
        card["online"] = online
    return templates.get_template("library.html").render(cards=cards, live=sum(statuses))


@app.get("/saved", response_class=HTMLResponse)
async def saved():
    return templates.get_template("saved.html").render()


@app.post("/personal")
async def annotations(request: Request):
    if (request.headers.get("origin") != f"http://{HOST}:{PORT}"
            or request.headers.get("content-type", "").split(";")[0] != "application/json"):
        return PlainTextResponse("Local access only", status_code=403)
    try:
        edit = Edit.model_validate_json(await request.body())
    except ValueError:
        return PlainTextResponse("Invalid edit", status_code=400)
    try:
        cards = read_catalog(CATALOG, counts=False)
        return await asyncio.to_thread(personal, CATALOG.parent, cards, edit)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        return PlainTextResponse("Saved pages unavailable", status_code=503)


@app.post("/search")
async def search(request: Request):
    if (request.headers.get("origin") != f"http://{HOST}:{PORT}"
            or request.headers.get("content-type", "").split(";")[0] != "application/json"):
        return PlainTextResponse("Local search only", status_code=403)
    try:
        payload = await request.json()
        query = payload["query"]
        port, offset = payload.get("port", 0), payload.get("offset", 0)
        if (not isinstance(query, str) or len(query) > 160 or type(port) is not int
                or not 0 <= port <= 65535 or type(offset) is not int or not 0 <= offset <= 1000000):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        return PlainTextResponse("Invalid search", status_code=400)
    try:
        cards = read_catalog(CATALOG, counts=False)
        return await asyncio.to_thread(search_index.query, CATALOG.parent, cards, query, port, offset)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
        return PlainTextResponse("Search unavailable", status_code=503)


@app.api_route("/view/{port}/{path:path}", methods=["GET", "HEAD"])
async def view(port: int, path: str, request: Request):
    """Relay only configured local viewers. Never forward credentials or redirects."""
    try:
        ports = {c["port"] for c in read_catalog(CATALOG, counts=False)}
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    if (port not in ports
            or any(part in {".", ".."} for part in path.split("/"))
            or not re.fullmatch(r"[\w./ -]*", path) or path.startswith("/")):
        return PlainTextResponse("Unknown collection or path", status_code=404)
    headers = {"Accept-Encoding": "identity"}
    if "range" in request.headers:
        headers["Range"] = request.headers["range"]
    client = httpx.AsyncClient(trust_env=False, timeout=45)
    try:
        target = client.build_request(request.method, f"http://{HOST}:{port}/{path}", headers=headers)
        upstream = await client.send(target, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        return PlainTextResponse("Viewer unavailable. Return to the library and refresh.", status_code=503)
    if upstream.status_code not in {200, 206, 416}:
        await upstream.aclose()
        await client.aclose()
        return PlainTextResponse("Media or page unavailable", status_code=404 if upstream.status_code == 404 else 503)

    async def chunks():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    allowed = {"content-type", "content-length", "content-range", "accept-ranges", "content-encoding"}
    out = {k: v for k, v in upstream.headers.items() if k in allowed}
    out["content-security-policy"] = (
        "default-src 'self' data:; worker-src 'self' blob:; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'"
    )
    if (request.method == "GET" and upstream.status_code == 200
            and out.get("content-type", "").startswith("text/html") and "content-encoding" not in out):
        content = b"".join([chunk async for chunk in chunks()])
        assets = (b'<link rel="stylesheet" href="/static/personal.css">'
                  b'<script defer src="/static/personal.js"></script>')
        out.pop("content-length", None)
        return Response(content.replace(b"</head>", assets + b"</head>", 1), headers=out)
    return StreamingResponse(chunks(), status_code=upstream.status_code, headers=out)


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT, access_log=False, proxy_headers=False)
