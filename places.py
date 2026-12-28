"""Private place names, recollections and explicit links to archive pages."""
import sqlite3
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

import albums
from personal import database, page_key
import timeline


class PlaceEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["list", "show", "create", "edit", "delete", "add", "remove", "pin", "unpin"]
    place: str = Field(default="", max_length=32)
    version: str = Field(default="", max_length=32)
    pin: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=100)
    memories: str = Field(default="", max_length=4000)
    member: str = Field(default="", max_length=32)
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)


def pin_id(point):
    return uuid.uuid5(uuid.NAMESPACE_URL, "keepsakes:point:%.3f,%.3f" % point).hex


def mapped(root, cards, pin):
    photos = [c for c in cards if (c.get("timeline") or {}).get("kind") in {"album", "paired"}]
    groups, _ = timeline.locations(root, photos)
    return next((items for point, items in groups.items() if pin_id(point) == pin), [])


def places(root, cards, edit, data=None):
    root = root.resolve()
    action = edit.action
    page = None
    if edit.port or action == "add":
        card = next((c for c in cards if c["port"] == edit.port), None)
        page = page_key(root, card, edit.path)
    if action == "pin" or (action == "create" and edit.pin):
        if not edit.pin or not mapped(root, cards, edit.pin):
            raise HTTPException(404)
    with database(root, data) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS places (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT UNIQUE,
            memories TEXT NOT NULL, pin TEXT UNIQUE, version TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS place_pages (
            id TEXT PRIMARY KEY, place TEXT NOT NULL REFERENCES places(id) ON DELETE CASCADE,
            collection TEXT NOT NULL, path TEXT NOT NULL, title TEXT NOT NULL,
            UNIQUE(place,collection,path))""")
        db.execute("BEGIN" if action in {"list", "show"} else "BEGIN IMMEDIATE")
        if action == "list":
            return [dict(row) for row in db.execute("""
                SELECT p.id,p.name,p.pin,p.version,count(l.id) AS manual,
                       coalesce(max(l.collection=? AND l.path=?),0) AS included
                FROM places p LEFT JOIN place_pages l ON p.id=l.place
                GROUP BY p.id ORDER BY p.normalized""", page or (None, None))]
        key = edit.place
        version = uuid.uuid4().hex
        if action != "create":
            row = db.execute("SELECT * FROM places WHERE id=?", (key,)).fetchone()
            if not row:
                raise HTTPException(404)
            if action == "show":
                members = db.execute("SELECT * FROM place_pages WHERE place=? ORDER BY rowid DESC",
                                     (key,)).fetchall()
                db.commit()
                result = albums.describe(root, cards, row, members)
                photos = mapped(root, cards, row["pin"]) if row["pin"] else []
                return dict(result, memories=row["memories"], pin=row["pin"], photos=photos)
            if row["version"] != edit.version:
                raise HTTPException(409)
        if action == "delete":
            db.execute("DELETE FROM places WHERE id=?", (key,))
            return {"deleted": True}
        if action in {"create", "edit"}:
            name = " ".join(edit.name.split())
            if not name:
                raise HTTPException(400)
            fields = (name, name.casefold(), edit.memories.strip())
            try:
                if action == "create":
                    key = uuid.uuid4().hex
                    db.execute("INSERT INTO places VALUES (?,?,?,?,NULL,?)", (key, *fields, version))
                else:
                    db.execute("UPDATE places SET name=?,normalized=?,memories=? WHERE id=?", (*fields, key))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Duplicate name")
        if action == "pin" or (action == "create" and edit.pin):
            try:
                if not db.execute("UPDATE places SET pin=? WHERE id=? AND pin IS NULL", (edit.pin, key)).rowcount:
                    raise HTTPException(409)
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Location already named")
        if action == "unpin":
            db.execute("UPDATE places SET pin=NULL WHERE id=?", (key,))
        if action == "add" or (action == "create" and page):
            db.execute("""INSERT INTO place_pages VALUES (?,?,?,?,?)
                          ON CONFLICT(place,collection,path) DO NOTHING""",
                       (uuid.uuid4().hex, key, *page, edit.title.strip() or page[1] or card["title"]))
        if action == "remove":
            if not db.execute("DELETE FROM place_pages WHERE place=? AND id=?", (key, edit.member)).rowcount:
                raise HTTPException(404)
        db.execute("UPDATE places SET version=? WHERE id=?", (version, key))
        return dict(id=key, version=version)
