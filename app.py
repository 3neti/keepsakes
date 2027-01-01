"""Private library for local viewers or mounted cloud collections."""
import calendar
import atexit
import asyncio
import json
import os
import re
import sqlite3
import tomllib
from contextlib import closing
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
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
from albums import AlbumEdit, albums
from stories import StoryEdit, stories
from places import PlaceEdit, places, pin_id
from people import PersonEdit, birthdays, people
from settings import Settings, environment
from library_search import LibrarySearch
import timeline
import photo_imports
import redemption
import redeemers
import riders
import periods
import stamps

search_index = LibrarySearch()
atexit.register(search_index.close)
BASE = Path(__file__).resolve().parent
settings = Settings(environment())
CATALOG = settings.catalog
HOST = settings.bind
PORT = settings.port
templates = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape())
templates.globals.update(app_name=settings.name, cloud=settings.cloud)
app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")


@app.middleware("http")
async def private(request: Request, call_next):
    navigation = (settings.cloud and request.method == "GET"
                  and request.headers.get("sec-fetch-mode") == "navigate")
    if (request.headers.get("host") != settings.origin.split("://")[1]
            or (not navigation and request.headers.get("sec-fetch-site", "none") not in {"same-origin", "none"})):
        return PlainTextResponse("Access denied", status_code=403)
    if (not settings.builtin or settings.login.vault is None) and os.path.lexists(settings.data / "identity/library-lock"):
        return PlainTextResponse("Use the protected Herd library", status_code=403)
    if settings.builtin:
        response = await settings.login.handle(request, call_next, settings.origin)
    elif settings.cloud and not settings.authorized(request.headers.get("authorization", "")):
        return PlainTextResponse("Authentication required", status_code=401,
                                 headers={"Cache-Control": "no-store"})
    else:
        response = await call_next(request)
    login_page = settings.builtin and request.url.path in {"/auth/login", "/auth/unlock"}
    if not request.url.path.startswith("/view/") and not login_page:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'"
        )
        if request.url.path.startswith("/manual/"):
            # Material embeds its navigation icons as SVG image data.
            response.headers["Content-Security-Policy"] += "; img-src 'self' data:"
    response.headers.update({
        "Cache-Control": "private, no-store",
        # Chrome suppresses the Origin of form POSTs under no-referrer.
        "Referrer-Policy": "same-origin" if login_page else "no-referrer",
        "Cross-Origin-Resource-Policy": "same-origin",
        "X-Content-Type-Options": "nosniff",
    })
    return response


def current_viewer():
    return settings.login.viewer_scope.get() if settings.builtin else None


def current_catalog():
    viewer = current_viewer()
    return viewer.catalog if viewer else CATALOG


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


SHARED = ("lightbox", "saved")
JOURNAL = ("evidence", "amounts", "sorting")
LAYOUTS = {"standard": SHARED, "album": SHARED, "journal": SHARED + JOURNAL, "auto": SHARED + JOURNAL}


def presentation(options, links):
    """Only pass public, validated display options to an archive page."""
    if not isinstance(options, dict) or options.keys() - {"layout", "widgets", "navigation", "density"}:
        raise ValueError("Invalid presentation options")
    layout = options.get("layout", "auto")
    if not isinstance(layout, str) or layout not in LAYOUTS:
        raise ValueError("Invalid layout")
    widgets = options.get("widgets", list(LAYOUTS[layout]))
    if (not isinstance(widgets, list) or any(w not in LAYOUTS[layout] for w in widgets)
            or len(set(widgets)) != len(widgets)):
        raise ValueError("Invalid widgets for layout")
    density = options.get("density", "album")
    if density not in ("album", "compact") or ("density" in options and layout not in ("album", "auto")):
        raise ValueError("Invalid album density")
    navigation = options.get("navigation", "native")
    if navigation not in ("native", "sections"):
        raise ValueError("Invalid navigation")
    return dict(layout=layout, widgets=widgets, density=density,
                sections=links if navigation == "sections" else {})


def read_catalog(path, *, counts=True, include_herd=False):
    cards = []
    if not path.exists():
        return cards
    config = tomllib.loads(path.read_text())
    for row in config["collection"]:
        herd_site = row.get("herd_site", False)
        if type(herd_site) is not bool:
            raise ValueError("Invalid Herd flag")
        if herd_site and not (settings.herd or include_herd):
            continue
        port = row["port"]
        if (type(port) is not int or port == PORT or not 1024 <= port <= 65535
                or any(card["port"] == port for card in cards)):
            raise ValueError("Invalid viewer port")
        links = row.get("links", {})
        if not isinstance(links, dict) or not all(
                label.strip() and isinstance(slug, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", slug)
                for label, slug in links.items()):
            raise ValueError("Invalid section")
        display = presentation(row.get("presentation", {}), links)
        source_spec = row.get("timeline")
        if source_spec is not None and (
                not isinstance(source_spec, dict) or set(source_spec) != {"kind", "source"}
                or source_spec["kind"] not in timeline.KINDS or not isinstance(source_spec["source"], str)
                or not row.get("search")):
            raise ValueError("Invalid timeline source")
        count = None
        try:
            source = (path.parent / row["index"]).resolve()
            if counts and source.is_relative_to(path.parent.resolve()) and source.suffix == ".json":
                mapping = json.loads(source.read_text())
                count = len({value for key, value in mapping.items()
                             if key.startswith(row.get("prefix", ""))})
                if row["index"] == "photo-memories/media-library/paths.json":
                    count += getattr(getattr(path, "viewer", None), "count", 0)
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        cards.append(dict(herd_site=herd_site, identity=row["index"], manifest=row.get("manifest"),
                          key_file=row.get("key_file"), objects=row.get("objects"),
                          title=row["title"], description=row["description"],
                          label=row["label"], links=links, count=count,
                          search=row.get("search"), gateway=row.get("gateway"),
                          python=row.get("python"), args=row.get("args", []),
                          presentation=display, timeline=source_spec, port=port, url=f"/view/{port}/"))
    return cards


VIEW_POLICY = (
        "default-src 'self' data:; worker-src 'self' blob:; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none'"
    )

def library_navigation():
    try:
        cards = read_catalog(current_catalog(), counts=False)
        unified = settings.herd and bool(redeemers.directory(current_catalog().parent, cards))
        museum = next((c["url"] + "stamp-museum/" for c in cards
                       if c.get("herd_site") and stamps.museum(current_catalog().parent, c)), None)
        return dict(collections=[(c["url"], c["title"]) for c in cards],
                    unified=unified, museum=museum)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return dict(collections=[], unified=False, museum=None)


templates.globals["library_navigation"] = library_navigation
templates.globals["tray_scope"] = lambda: settings.login.tray_scope.get() if settings.builtin else "tab"


def decorate(content, display=None):
    if display is None:
        display = presentation({}, {})
    config = escape(json.dumps(display, ensure_ascii=True))
    assets = f'<meta name="ks-presentation" content="{config}">'.encode()
    assets += (b'<link rel="stylesheet" href="/static/personal.css">'
               b'<link rel="stylesheet" href="/static/albums.css">'
               b'<script defer src="/static/albums.js"></script>'
               b'<script defer src="/static/stories.js"></script>'
               b'<script defer src="/static/places.js"></script>'
               b'<script defer src="/static/people.js"></script>'
               b'<script defer src="/static/personal.js"></script>')
    if display.get("periods"):
        assets = b'<script defer src="/static/periods.js"></script>' + assets
    if "record" in display:
        assets += b'<link rel="stylesheet" href="/static/record.css">'
    if "redemption" in display:
        assets = (b'<link rel="stylesheet" href="/static/redemption.css">'
                  b'<script defer src="/static/redemption.js"></script>') + assets
    if "lightbox" in display["widgets"]:
        assets += b'<link rel="stylesheet" href="/static/photoswipe/photoswipe.css">'
    if display["layout"] != "standard" or "lightbox" in display["widgets"]:
        assets += (b'<link rel="stylesheet" href="/static/gallery.css">'
                   b'<script type="module" src="/static/gallery.js"></script>')
    if settings.cloud:
        assets += b'<script defer src="/static/session.js"></script>'
    assets += b'<link rel="stylesheet" href="/static/shell.css"><script defer src="/static/shell.js"></script>'
    page = content.replace(b"</head>", assets + b"</head>", 1)
    shell = templates.get_template("shell.html").render().encode()
    return re.sub(rb"<body(?:\s[^>]*)?>", lambda m: m[0] + shell, page, count=1, flags=re.I)


collections = {}
if settings.cloud and not settings.herd:
    from cloud_view import Collection
    if not os.access(settings.data, os.W_OK):
        raise ValueError("Mount a writable data volume")
    catalog_cards = read_catalog(current_catalog(), counts=False)
    for card in catalog_cards:
        if card["port"] in collections:
            raise ValueError("Duplicate collection port")
        collections[card["port"]] = Collection(settings, card)
    if not collections:
        raise ValueError("Configure at least one collection")


def local_online(card):
    if settings.builtin and settings.login.vault and not card.get("herd_site"):
        return (current_catalog().parent / card["search"]).is_file()
    if not card.get("herd_site"):
        return viewer_online(card["port"])
    from cloud_view import Collection
    try:
        Collection(settings, card, catalog=current_catalog())
        return True
    except (ValueError, OSError):
        return False


def library_counts(data):
    file = data / "personal.sqlite3"
    sections = ("people", "places", "albums", "stories")
    if file.is_symlink():
        return {}
    if not file.exists():
        return dict.fromkeys(sections, 0)
    try:
        with closing(sqlite3.connect(file.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return {name: db.execute(f"SELECT count(*) FROM {name}").fetchone()[0] if name in tables else 0
                    for name in sections}
    except (OSError, sqlite3.Error):
        return {}


def on_this_day(cards, today):
    events, unavailable = timeline.entries(current_catalog().parent, cards)
    stamp = today.isoformat()
    memories = [event for event in events if event["date"][5:10] == stamp[5:]
                and event["date"][:4] < stamp[:4]]
    try:
        celebrations = birthdays(settings.data, today)
    except (sqlite3.Error, OSError):
        celebrations = None
    upcoming = None
    if not memories and not unavailable:
        dates = {event["date"][5:10] for event in events if event["date"] and event["date"][5:10] != stamp[5:]}
        if dates:
            month, day = map(int, min(dates, key=lambda d: (d < stamp[5:], d)).split("-"))
            upcoming = dict(month=month, day=day, label=f"{calendar.month_name[month]} {day}")
    return dict(upcoming=upcoming, label=today.strftime("%B %d").replace(" 0", " "), memories=memories,
                birthdays=celebrations, unavailable=unavailable)


@app.get("/", response_class=HTMLResponse)
async def library():
    try:
        cards = read_catalog(current_catalog())
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return PlainTextResponse("Check your local library.toml configuration.", status_code=503)
    if settings.cloud and not settings.herd:
        statuses = [card["port"] in collections for card in cards]
    else:
        statuses = await asyncio.gather(*(asyncio.to_thread(local_online, c) for c in cards))
    for card, online in zip(cards, statuses):
        card["online"] = online
    for card in cards:
        available = redemption.directories(current_catalog().parent, card)
        if available:
            card["links"] = {redemption.SECTIONS[slug]: slug for slug in
                             ("pay-codes", "redeemers", "redemptions", "integrity") if slug in available}
    day, counts = await asyncio.gather(
        asyncio.to_thread(on_this_day, cards, datetime.now(ZoneInfo("Asia/Manila")).date()),
        asyncio.to_thread(library_counts, settings.data))
    return templates.get_template("library.html").render(cards=cards, live=sum(statuses), day=day, counts=counts)


@app.get("/map", response_class=HTMLResponse)
def memory_map():
    try:
        cards = [card for card in read_catalog(current_catalog(), counts=False)
                 if (card["timeline"] or {}).get("kind") in {"album", "paired"}]
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    groups, unavailable = timeline.locations(current_catalog().parent, cards)
    return templates.get_template("map.html").render(groups=groups, pin_id=pin_id, unavailable=unavailable,
                                                      count=sum(map(len, groups.values())))


@app.get("/calendar", response_class=HTMLResponse)
def memory_calendar(month: int | None = None, day: int | None = None):
    today = datetime.now(ZoneInfo("Asia/Manila")).date()
    selected = today.month if month is None else month
    if not 1 <= selected <= 12:
        return PlainTextResponse("Invalid month", status_code=400)
    # The calendar spans every year, including leap days.
    days = range(1, calendar.monthrange(2000, selected)[1] + 1)
    if day is not None and day not in days:
        return PlainTextResponse("Invalid day", status_code=400)
    try:
        cards = read_catalog(current_catalog(), counts=False)
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    events, unavailable = timeline.entries(current_catalog().parent, cards)
    counts = [0] * 13
    memories = {n: [] for n in days}
    for event in events:
        if event["date"]:
            number = int(event["date"][5:7])
            counts[number] += 1
            if number == selected:
                memories[int(event["date"][8:10])].append(event)
    celebrations = {n: [] for n in days}
    try:
        for person in birthdays(settings.data, today, f"{selected:02d}-%"):
            celebrations[int(person["day"])].append(person)
        birthdays_available = True
    except (sqlite3.Error, OSError):
        birthdays_available = False
    if day is None:
        day = today.day if month is None else next((n for n in days if memories[n] or celebrations[n]), 1)
    years = {}
    for item in memories[day]:
        years.setdefault(item["date"][:4], []).append(item)
    return templates.get_template("calendar.html").render(years=years,
        months=calendar.month_name, counts=counts, month=selected, day=day, days=days,
        memories=memories, celebrations=celebrations, birthdays_available=birthdays_available,
        unavailable=unavailable)


@app.get("/timeline", response_class=HTMLResponse)
async def chronology():
    try:
        cards = [c for c in read_catalog(current_catalog(), counts=False) if c["timeline"]]
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    events, unavailable = await asyncio.to_thread(timeline.entries, current_catalog().parent, cards)
    return templates.get_template("timeline.html").render(cards=cards, events=events, unavailable=unavailable)


@app.get("/manual/{path:path}", include_in_schema=False)
async def manual(request: Request, path: str):
    """Serve only the generated public edition through the normal viewer middleware."""
    folder = settings.data / "handbook" / "site"
    if folder.is_symlink() or not (folder / "index.html").is_file():
        return PlainTextResponse("Manual unavailable. See docs/index.md in the Keepsakes checkout.", status_code=503)
    if path.startswith("/") or ".." in path.split("/") or "\\" in path:
        return Response(status_code=404)
    response = await StaticFiles(directory=folder, html=True).get_response(path or ".", request.scope)
    if getattr(request.state, "public_manual", False):
        return response
    if settings.cloud and response.status_code == 200 and response.media_type == "text/html":
        html = await asyncio.to_thread(Path(response.path).read_text)
        return HTMLResponse(html.replace("</head>", '<script src="/static/session.js" defer></script></head>', 1))
    return response


@app.get("/auth/check")
async def session_check():
    return Response(status_code=204 if settings.cloud else 404)


@app.get("/saved", response_class=HTMLResponse)
async def saved():
    return templates.get_template("saved.html").render()


@app.get("/albums", response_class=HTMLResponse)
async def album_page():
    return templates.get_template("albums.html").render()


@app.get("/riders", response_class=HTMLResponse)
@app.get("/redemptions", response_class=HTMLResponse)
@app.get("/redeemers", response_class=HTMLResponse)
async def unified_redeemers(request: Request):
    if not settings.herd:
        return Response(status_code=404)
    cards = read_catalog(current_catalog(), counts=False)
    data = redeemers.directory(current_catalog().parent, cards)
    if not data:
        return Response(status_code=404)
    if request.url.path == "/riders":
        try:
            gallery = await asyncio.to_thread(riders.gallery, current_catalog().parent, cards, data)
        except (ValueError, OSError, KeyError, TypeError):
            return PlainTextResponse("Check the local Rider and redemption indexes.", status_code=503)
        return templates.get_template("riders.html").render(**gallery)
    if request.url.path == "/redemptions":
        ledger = redeemers.ledger(data)
        if any("evidence" not in row for row in ledger["rows"]):
            return PlainTextResponse("Rebuild the unified index with redeemers.py to include evidence.", status_code=503)
        return templates.get_template("redemptions.html").render(review_thumbnail=redeemers.review_thumbnail, **ledger)
    return templates.get_template("redeemers.html").render(review_thumbnail=redeemers.review_thumbnail, **data)


@app.get("/people", response_class=HTMLResponse)
async def people_page():
    try:
        cards = read_catalog(current_catalog(), counts=False)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    sources = [(card["title"], label, card["url"] + slug + "/")
               for card in cards for label, slug in card["links"].items()
               if slug in {"people", "redeemers", "issuers"}]
    return templates.get_template("people.html").render(sources=sources, unified=settings.herd and bool(redeemers.directory(current_catalog().parent, cards)))


@app.get("/places", response_class=HTMLResponse)
async def place_directory():
    return templates.get_template("places.html").render()


@app.get("/stories", response_class=HTMLResponse)
async def story_directory():
    return templates.get_template("stories.html").render()


@app.post("/stories")
@app.post("/places")
@app.post("/people")
@app.post("/albums")
@app.post("/personal")
async def annotations(request: Request):
    if (request.headers.get("origin") != settings.origin
            or request.headers.get("content-type", "").split(";")[0] != "application/json"):
        return PlainTextResponse("Invalid origin or format", status_code=403)
    try:
        model, handler = {"/stories": (StoryEdit, stories),
                          "/places": (PlaceEdit, places), "/people": (PersonEdit, people), "/albums": (AlbumEdit, albums),
                          "/personal": (Edit, personal)}[request.scope["path"]]
        edit = model.model_validate_json(await request.body())
    except ValueError:
        return PlainTextResponse("Invalid edit", status_code=400)
    try:
        cards = read_catalog(current_catalog(), counts=False)
        return await asyncio.to_thread(handler, current_catalog().parent, cards, edit,
                                       settings.data)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        return PlainTextResponse("Saved pages unavailable", status_code=503)


if settings.builtin and settings.login.vault is not None:
    from photo_uploads import PhotoUploads

    photo_uploads = PhotoUploads()

    @app.post("/photo-import/{action}")
    async def photo_import(request: Request, action: str):
        return await photo_uploads.handle(request, settings, action)

    @app.get("/photo-import/{batch}/{item}/{kind}.jpg")
    async def imported_picture(request: Request, batch: str, item: str, kind: str):
        return await photo_uploads.picture(request, settings, batch, item, kind)


@app.post("/search")
async def search(request: Request):
    if (request.headers.get("origin") != settings.origin
            or request.headers.get("content-type", "").split(";")[0] != "application/json"):
        return PlainTextResponse("Invalid search origin or format", status_code=403)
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
        cards = read_catalog(current_catalog(), counts=False)
        viewer = current_viewer()
        index = viewer.search if viewer else search_index
        return await asyncio.to_thread(index.query, current_catalog().parent, cards, query, port, offset)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
        return PlainTextResponse("Search unavailable", status_code=503)


@app.api_route("/view/{port}/{path:path}", methods=["GET", "HEAD"])
async def view(port: int, path: str, request: Request):
    """Relay only configured local viewers. Never forward credentials or redirects."""
    try:
        cards = {c["port"]: c for c in read_catalog(current_catalog(), counts=False)}
    except (ValueError, OSError, KeyError, TypeError, AttributeError):
        return PlainTextResponse("Catalog unavailable", status_code=503)
    if (port not in cards
            or any(part in {".", ".."} for part in path.split("/"))
            or not re.fullmatch(r"[\w./ -]*", path) or path.startswith("/")):
        return PlainTextResponse("Unknown collection or path", status_code=404)

    if path.startswith("rider-previews/"):
        body = await asyncio.to_thread(redemption.preview_bytes, current_catalog().parent, cards[port], path)
        if body is None:
            return Response(status_code=404)
        return Response(body if request.method == "GET" else b"", media_type="image/png",
                        headers={"Content-Length": str(len(body)), "Cache-Control": "private, no-store",
                                 "Content-Security-Policy": VIEW_POLICY})

    def render_page(content):
        content = photo_imports.enhance(content, current_catalog().parent, settings.data, cards[port],
                                       path, request.query_params, templates)
        if (settings.builtin and current_viewer() and cards[port].get("identity") == "photo-memories/media-library/paths.json"
                and path in {"", "index.html", "photos/", "photos/index.html"}):
            picker = templates.get_template("add_photos.html").render().encode()
            content = content.replace(b"</body>", picker + b"</body>", 1)
        if (cards[port].get("identity") == "photo-memories/media-library/paths.json"
                and getattr(current_viewer(), "photo_error", False)):
            content = re.sub(rb"<article [^>]*>", lambda m: m[0] +
                             b'<p role="alert">Some local imports could not be loaded. '
                             b'Keep your files and check the encrypted batches.</p>', content, count=1)
        display = redemption.display(current_catalog().parent, cards[port], path, content)
        if display["layout"] == "journal":
            record = timeline.record_context(current_catalog().parent, cards[port], path)
            if record:
                display = dict(display, record=record)
        spans = periods.lookup(current_catalog().parent, cards[port], path)
        return decorate(content, dict(display, periods=spans) if spans else display)

    locked_mode = settings.builtin and settings.login.vault is not None
    if locked_mode or cards[port].get("herd_site") or (settings.cloud and not settings.herd):
        if locked_mode or cards[port].get("herd_site"):
            from cloud_view import Collection
            try:
                collection = Collection(settings, cards[port], getattr(request.state, "media_keys", None), catalog=current_catalog())
            except (ValueError, OSError, KeyError):
                return Response(status_code=404)
        else:
            if port not in collections:
                return Response(status_code=404)
            collection = collections[port]
        if path.startswith("stamp-images/"):
            body = await asyncio.to_thread(stamps.image_bytes, current_catalog().parent, cards[port], path)
            if body is None:
                return Response(status_code=404)
            return Response(body if request.method == "GET" else b"", media_type="image/png",
                            headers={"Content-Length": str(len(body)), "Content-Security-Policy": VIEW_POLICY})
        combined = redemption.combined_page(current_catalog().parent, cards[port], path)
        if combined is not None:
            body = render_page(combined)
            response = HTMLResponse(body if request.method == "GET" else b"",
                                    headers={"Content-Length": str(len(body))})
        else:
            response = await asyncio.to_thread(collection.response, path, request, render_page)
        response.headers["Content-Security-Policy"] = VIEW_POLICY
        return response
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
    out["content-security-policy"] = VIEW_POLICY
    if (request.method == "GET" and upstream.status_code == 200
            and out.get("content-type", "").startswith("text/html") and "content-encoding" not in out):
        content = b"".join([chunk async for chunk in chunks()])
        out.pop("content-length", None)
        return Response(render_page(content), headers=out)
    return StreamingResponse(chunks(), status_code=upstream.status_code, headers=out)


if __name__ == "__main__":
    os.umask(0o077)
    uvicorn.run(app, host=HOST, port=PORT, access_log=False, proxy_headers=False)
