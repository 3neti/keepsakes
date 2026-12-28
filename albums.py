"""Ordered references to archive pages in the private Saved database."""
import sqlite3
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from personal import PageRef, database, page_key, selected_pages
import timeline


class AlbumEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    pages: list[PageRef] = Field(default_factory=list, max_length=100)
    action: Literal["list", "show", "create", "rename", "delete", "add", "remove", "earlier", "later", "add-many"]
    album: str = Field(default="", max_length=32)
    version: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=80)
    member: str = Field(default="", max_length=32)
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)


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
    action = edit.action
    batch = None
    if action == "add-many" or (action == "create" and edit.pages):
        batch = selected_pages(root, cards, edit.pages)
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
        db.commit()
        events, _ = timeline.entries(root, cards)
        previews = {event["url"]: event["thumb"] for event in events if event["thumb"]}
        urls = {card["identity"]: card["url"] for card in cards}
        covers = {}
        for member in pages:
            url = urls.get(member["collection"], "") + member["path"]
            if url in previews:
                covers.setdefault(member["album"], previews[url])
        return [dict(item, thumb=covers.get(item["id"], "")) for item in listing]
    if action != "create":
        album = db.execute("SELECT * FROM albums WHERE id=?", (identity,)).fetchone()
        if album is None:
            raise HTTPException(404)
        if action == "show":
            members = db.execute("SELECT * FROM album_pages WHERE album=? ORDER BY position",
                                 (identity,)).fetchall()
            db.commit()
            return describe(root, cards, album, members)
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
        if batch and not changed:
            return dict(id=identity, version=edit.version, changed=0)
    if action in {"earlier", "later", "remove"}:
        rows = db.execute("SELECT id,position FROM album_pages WHERE album=? ORDER BY position",
                          (identity,)).fetchall()
        index = next((i for i, row in enumerate(rows) if row["id"] == edit.member), None)
        if index is None:
            raise HTTPException(404)
        if action == "remove":
            db.execute("DELETE FROM album_pages WHERE album=? AND id=?", (identity, edit.member))
        else:
            other = index + (-1 if action == "earlier" else 1)
            if not 0 <= other < len(rows):
                raise HTTPException(400)
            db.executemany("UPDATE album_pages SET position=? WHERE id=?",
                           [(rows[other]["position"], edit.member), (rows[index]["position"], rows[other]["id"])])
    db.execute("UPDATE albums SET version=? WHERE id=?", (version, identity))
    return dict(id=identity, version=version, **({"changed": changed} if batch else {}))


def describe(root, cards, album, members):
    catalog = {card["identity"]: card for card in cards}
    events, _ = timeline.entries(root, cards) if members else ([], [])
    previews = {event["url"]: event for event in events}
    items = []
    for row in members:
        card = catalog.get(row["collection"])
        try:
            _, path = page_key(root, card, row["path"])
            url = card["url"] + path
        except (HTTPException, OSError):
            url = ""
        event = previews.get(url, {})
        items.append(dict(id=row["id"], title=row["title"], url=url, thumb=event.get("thumb", ""),
                          large=event.get("large", ""),
                          collection=card["title"] if card else "Unavailable collection"))
    return dict(id=album["id"], name=album["name"], version=album["version"], items=items)
