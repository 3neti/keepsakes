"""Private, page-level annotations independent of generated sites."""
import json
import os
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from typing import Literal

import redemption

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class PageRef(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    port: int
    path: str = Field(max_length=1024)
    title: str = Field(default="", max_length=300)


class Edit(BaseModel):
    pages: list[PageRef] = Field(default_factory=list, max_length=100)
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["read", "save", "list", "badges", "favorite-many", "tag-many"]
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)
    favorite: bool = False
    note: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    version: str = Field(default="", max_length=32)


def page_key(root, card, path):
    if (not card or not card["search"] or not re.fullmatch(r"[\w./ -]*", path)
            or path.startswith("/") or "//" in path or set(path.split("/")) & {".", ".."}):
        raise HTTPException(404)
    if path.split("/")[-1] == "index.html":
        path = path[:-10]
    if redemption.combined_page(root, card, path) is not None:
        return card["identity"], path
    site = (root / card["search"]).parent.parent.resolve()
    page = (site / path / "index.html" if not path or path.endswith("/") else site / path).resolve()
    if (not site.is_relative_to(root) or not page.is_relative_to(site)
            or page.suffix != ".html" or not page.is_file()):
        raise HTTPException(404)
    return card["identity"], path


@contextmanager
def database(root, data):
    root = root.resolve()
    if root.is_relative_to(os.path.dirname(os.path.realpath(__file__))):
        raise HTTPException(503)
    file = (data or root) / "personal.sqlite3"
    fd = os.open(file, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    with closing(sqlite3.connect(file)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS saved (
            collection TEXT, path TEXT, title TEXT, favorite INTEGER,
            note TEXT, tags TEXT, version TEXT, PRIMARY KEY(collection,path))""")

        yield db


def badges(db, catalog):
    """Return flags only. Organizer tables are created on first use."""
    pages = {}

    def flags(row):
        source = catalog.get(row["collection"])
        if not source:
            return None
        key = (source["port"], row["path"])
        return pages.setdefault(key, dict(port=key[0], path=key[1]))

    for row in db.execute("""SELECT collection, path, favorite,
                             note != '' AS noted, tags != '[]' AS tagged FROM saved"""):
        item = flags(row)
        if item is not None:
            item.update(favorite=bool(row["favorite"]), annotated=bool(row["noted"] or row["tagged"]),
                        noted=bool(row["noted"]), tagged=bool(row["tagged"]))

    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, label in (("album_pages", "album"), ("person_links", "person"),
                         ("place_pages", "place"), ("story_entries", "story")):
        if table in tables:
            for row in db.execute(f"SELECT DISTINCT collection, path FROM {table} WHERE collection IS NOT NULL"):
                item = flags(row)
                if item is not None:
                    item[label] = True
    return list(pages.values())


def selected_pages(root, cards, pages):
    if not pages:
        raise HTTPException(400)
    catalog = {card["port"]: card for card in cards}
    selected = {}
    for page in pages:
        card = catalog.get(page.port)
        key = page_key(root, card, page.path)
        selected.setdefault(key, page.title.strip() or key[1] or card["title"])
    return selected


def normalized_tags(values):
    tags = {}
    for tag in values:
        tag = tag.strip()
        if len(tag) > 40 or "," in tag:
            raise HTTPException(400)
        if tag:
            tags.setdefault(tag.casefold(), tag)
    if len(tags) > 20:
        raise HTTPException(400, "Too many tags")
    return list(tags.values())


def organize_many(db, pages, edit):
    favorite = edit.action == "favorite-many"
    additions = [] if favorite else normalized_tags(edit.tags)
    if not favorite and not additions:
        raise HTTPException(400)
    db.execute("BEGIN IMMEDIATE")
    changed = 0
    for key, title in pages.items():
        row = db.execute("SELECT * FROM saved WHERE collection=? AND path=?", key).fetchone()
        existing = json.loads(row["tags"]) if row else []
        tags = normalized_tags(existing + additions)
        if row and tags == existing and (not favorite or row["favorite"]):
            continue
        db.execute("""INSERT INTO saved VALUES (?,?,?,?,?,?,?) ON CONFLICT(collection,path)
                      DO UPDATE SET favorite=excluded.favorite,tags=excluded.tags,version=excluded.version""",
                   (*key, title, favorite or bool(row and row["favorite"]), "",
                    json.dumps(tags), uuid.uuid4().hex))
        changed += 1
    return {"changed": changed}


def personal(root, cards, edit, data=None):
    root = root.resolve()
    catalog = {c["identity"]: c for c in cards}
    if edit.action in {"favorite-many", "tag-many"}:
        pages = selected_pages(root, cards, edit.pages)
        with database(root, data) as db:
            return organize_many(db, pages, edit)
    if edit.action not in ("list", "badges"):
        card = next((c for c in cards if c["port"] == edit.port), None)
        key = page_key(root, card, edit.path)
    with database(root, data) as db:
        if edit.action == "badges":
            return badges(db, catalog)

        def display(row):
            item = dict(row)
            source = catalog.get(item.pop("collection"))
            item.update(tags=json.loads(item["tags"]), favorite=bool(item["favorite"]),
                        port=source["port"] if source else 0,
                        collection=source["title"] if source else "Unavailable collection")
            return item

        if edit.action == "list":
            return [display(row) for row in db.execute("SELECT * FROM saved ORDER BY rowid DESC")]
        if edit.action == "save":
            db.execute("BEGIN IMMEDIATE")
        query = "SELECT * FROM saved WHERE collection=? AND path=?"
        row = db.execute(query, key).fetchone()
        empty = dict(favorite=False, note="", tags=[], version="")
        if edit.action == "read":
            return display(row) if row else empty
        if edit.version != (row["version"] if row else ""):
            raise HTTPException(409)
        tags = normalized_tags(edit.tags)
        if not (edit.favorite or edit.note.strip() or tags):
            db.execute("DELETE FROM saved WHERE collection=? AND path=?", key)
            return empty
        db.execute("INSERT OR REPLACE INTO saved VALUES (?,?,?,?,?,?,?)",
                   (*key, edit.title.strip() or key[1] or card["title"], edit.favorite,
                    edit.note.strip(), json.dumps(tags), uuid.uuid4().hex))
        return display(db.execute(query, key).fetchone())
