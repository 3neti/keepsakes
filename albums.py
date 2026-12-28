"""Ordered references to archive pages in the private Saved database."""
import sqlite3
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from personal import PageRef, database, page_key, selected_pages
import redeemers
import riders
import timeline


class AlbumEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    pages: list[PageRef] = Field(default_factory=list, max_length=100)
    action: Literal["list", "show", "create", "rename", "delete", "add", "remove", "earlier", "later", "add-many", "move", "set-cover", "auto-cover"]
    cover_index: int | None = Field(default=None, ge=0, lt=100)
    cover_thumb: str = Field(default="", max_length=1024)
    album: str = Field(default="", max_length=32)
    version: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=80)
    target: str = Field(default="", max_length=32)
    member: str = Field(default="", max_length=32)
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)


def selected_cover(root, cards, edit, batch):
    """Resolve a tray preview against its archive, never an arbitrary supplied URL."""
    if edit.cover_index is None and not edit.cover_thumb:
        return None
    if not batch or edit.cover_index is None or edit.cover_index >= len(edit.pages) or not edit.cover_thumb:
        raise HTTPException(400)
    ref = edit.pages[edit.cover_index]
    card = next(c for c in cards if c["port"] == ref.port)
    key = page_key(root, card, ref.path)
    url = card["url"] + key[1]
    thumb = edit.cover_thumb
    if "pay-codes/" in key[1]:
        data = redeemers.directory(root, cards)
        items = riders.gallery(root, cards, data)["items"] if data else []
        valid = any(item.get("image") == thumb and any(use["url"] == url for use in item["uses"])
                    for item in items)
    else:
        events, _ = timeline.entries(root, cards)
        valid = any(event["url"] == url and event["thumb"] == thumb for event in events)
        if not valid and "redemptions/" in key[1]:
            data = redeemers.directory(root, cards)
            valid = data and any(row["url"] == url and redeemers.review_thumbnail(row) == thumb
                                 for row in redeemers.ledger(data)["rows"])
    source = next((c for c in cards if thumb.startswith(c["url"])), None)
    if not valid or not source:
        raise HTTPException(400, "Unavailable cover")
    return key, source["identity"], thumb.removeprefix(source["url"])


def album_previews(root, cards, members):
    events, _ = timeline.entries(root, cards) if members else ([], [])
    previews = {event["url"]: event for event in events}
    if any("pay-codes/" in row["path"] for row in members):
        data = redeemers.directory(root, cards)
        if data:
            try:
                items = riders.gallery(root, cards, data)["items"]
            except (OSError, ValueError, KeyError, TypeError):
                items = []
            for item in items:
                if item.get("image"):
                    for use in item["uses"]:
                        previews.setdefault(use["url"], {"thumb": item["image"], "large": item["full"]})
    return previews


def albums(root, cards, edit, data=None):
    root = root.resolve()
    with database(root, data) as db:
        return manage(db, root, cards, edit)


def manage(db, root, cards, edit):
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("""CREATE TABLE IF NOT EXISTS albums (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT UNIQUE, version TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS album_pages (
        id TEXT PRIMARY KEY, album TEXT REFERENCES albums(id) ON DELETE CASCADE,
        collection TEXT, path TEXT, title TEXT, position INTEGER,
        UNIQUE(album, collection, path))""")
    db.execute("""CREATE TABLE IF NOT EXISTS album_covers (
        album TEXT PRIMARY KEY REFERENCES albums(id) ON DELETE CASCADE,
        member TEXT NOT NULL REFERENCES album_pages(id) ON DELETE CASCADE,
        source TEXT NOT NULL, preview TEXT NOT NULL)""")
    action = edit.action
    batch = None
    if action == "add-many" or (action == "create" and edit.pages):
        batch = selected_pages(root, cards, edit.pages)
    cover = selected_cover(root, cards, edit, batch)
    db.execute("BEGIN" if action in {"list", "show"} else "BEGIN IMMEDIATE")
    identity = edit.album
    version = uuid.uuid4().hex
    page = None
    if edit.port or action == "add":
        card = next((c for c in cards if c["port"] == edit.port), None)
        page = page_key(root, card, edit.path)
    if action == "list":
        listing = [dict(row) for row in db.execute("""
            SELECT a.id, a.name, a.version, count(p.id) AS count,
                   coalesce(max(p.collection=? AND p.path=?),0) AS included
            FROM albums a LEFT JOIN album_pages p ON a.id=p.album
            GROUP BY a.id ORDER BY a.normalized""", page or (None, None))]
        if page or not listing:
            return listing
        pages = db.execute("SELECT album,collection,path FROM album_pages ORDER BY position").fetchall()
        pinned = db.execute("SELECT * FROM album_covers").fetchall()
        db.commit()
        previews = album_previews(root, cards, pages)
        urls = {card["identity"]: card["url"] for card in cards}
        covers = {}
        for member in pages:
            url = urls.get(member["collection"], "") + member["path"]
            if previews.get(url, {}).get("thumb"):
                covers.setdefault(member["album"], previews[url]["thumb"])
        for pin in pinned:
            if pin["source"] in urls:
                covers[pin["album"]] = urls[pin["source"]] + pin["preview"]
        return [dict(item, thumb=covers.get(item["id"], "")) for item in listing]
    if action != "create":
        album = db.execute("SELECT * FROM albums WHERE id=?", (identity,)).fetchone()
        if album is None:
            raise HTTPException(404)
        if action == "show":
            members = db.execute("SELECT * FROM album_pages WHERE album=? ORDER BY position",
                                 (identity,)).fetchall()
            pin = db.execute("SELECT * FROM album_covers WHERE album=?", (identity,)).fetchone()
            db.commit()
            return describe(root, cards, album, members, pin)
        if album["version"] != edit.version:
            raise HTTPException(409)
    if action in {"create", "rename"}:
        name = " ".join(edit.name.split())
        if not name:
            raise HTTPException(400)
        try:
            if action == "create":
                identity = uuid.uuid4().hex
                db.execute("INSERT INTO albums VALUES (?,?,?,?)", (identity, name, name.casefold(), version))
            else:
                db.execute("UPDATE albums SET name=?, normalized=? WHERE id=?", (name, name.casefold(), identity))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Duplicate album")
    if action == "delete":
        db.execute("DELETE FROM albums WHERE id=?", (identity,))
        return {"deleted": True}
    if batch or action == "add" or (action == "create" and page):
        members = batch or {page: edit.title.strip() or page[1] or card["title"]}
        position = db.execute("SELECT coalesce(max(position),0)+1 FROM album_pages WHERE album=?",
                              (identity,)).fetchone()[0]
        changed = 0
        for key, title in members.items():
            changed += db.execute("""INSERT INTO album_pages VALUES (?,?,?,?,?,?)
                ON CONFLICT(album,collection,path) DO NOTHING""",
                (uuid.uuid4().hex, identity, *key, title, position + changed)).rowcount
        if cover:
            key, source, preview = cover
            member = db.execute("SELECT id FROM album_pages WHERE album=? AND collection=? AND path=?",
                                (identity, *key)).fetchone()
            db.execute("INSERT OR REPLACE INTO album_covers VALUES (?,?,?,?)",
                       (identity, member["id"], source, preview))
        if batch and not changed and not cover:
            return dict(id=identity, version=edit.version, changed=0)
    if action == "auto-cover":
        db.execute("DELETE FROM album_covers WHERE album=?", (identity,))
    if action == "set-cover":
        member = db.execute("SELECT * FROM album_pages WHERE album=? AND id=?",
                            (identity, edit.member)).fetchone()
        if member is None:
            raise HTTPException(404)
        card = next((c for c in cards if c["identity"] == member["collection"]), None)
        page_key(root, card, member["path"])
        preview = album_previews(root, cards, [member]).get(card["url"] + member["path"], {})
        thumb = preview.get("thumb", "")
        source = next((c for c in cards if thumb.startswith(c["url"])), None)
        if not source:
            raise HTTPException(400, "Unavailable cover")
        db.execute("INSERT OR REPLACE INTO album_covers VALUES (?,?,?,?)",
                   (identity, member["id"], source["identity"], thumb.removeprefix(source["url"])))
    if action in {"earlier", "later", "remove", "move"}:
        rows = db.execute("SELECT id,position FROM album_pages WHERE album=? ORDER BY position",
                          (identity,)).fetchall()
        index = next((i for i, row in enumerate(rows) if row["id"] == edit.member), None)
        if index is None:
            raise HTTPException(404)
        if action == "move":
            target = next((i for i, row in enumerate(rows) if row["id"] == edit.target), None)
            if target is None:
                raise HTTPException(404)
            rows.insert(target, rows.pop(index))
            db.executemany("UPDATE album_pages SET position=? WHERE album=? AND id=?",
                           [(i, identity, row["id"]) for i, row in enumerate(rows, 1)])
        elif action == "remove":
            db.execute("DELETE FROM album_pages WHERE album=? AND id=?", (identity, edit.member))
        else:
            other = index + (-1 if action == "earlier" else 1)
            if not 0 <= other < len(rows):
                raise HTTPException(400)
            db.executemany("UPDATE album_pages SET position=? WHERE id=?",
                           [(rows[other]["position"], edit.member), (rows[index]["position"], rows[other]["id"])])
    db.execute("UPDATE albums SET version=? WHERE id=?", (version, identity))
    return dict(id=identity, version=version, **({"changed": changed} if batch else {}))


def describe(root, cards, album, members, pin=None):
    catalog = {card["identity"]: card for card in cards}
    previews = album_previews(root, cards, members)
    items = []
    for row in members:
        card = catalog.get(row["collection"])
        try:
            _, path = page_key(root, card, row["path"])
            url = card["url"] + path
        except (HTTPException, OSError):
            url = ""
        event = previews.get(url, {})
        pinned = bool(pin and pin["member"] == row["id"] and pin["source"] in catalog)
        thumb = catalog[pin["source"]]["url"] + pin["preview"] if pinned else event.get("thumb", "")
        items.append(dict(id=row["id"], title=row["title"], url=url, thumb=thumb, cover=pinned,
                          large=event.get("large", "") if thumb == event.get("thumb") else "",
                          collection=card["title"] if card else "Unavailable collection"))
    return dict(id=album["id"], name=album["name"], version=album["version"], pinned=bool(pin), items=items)
