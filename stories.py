"""Chronological recollections and references to existing pages and profiles."""
import json
import uuid
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from albums import describe
from personal import database, page_key


class StoryEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["list", "show", "create", "rename", "delete", "add", "edit", "remove", "choices"]
    story: str = Field(default="", max_length=32)
    version: str = Field(default="", max_length=32)
    entry: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=140)
    day: str = Field(default="", max_length=10)
    text: str = Field(default="", max_length=8000)
    people: list[str] = Field(default_factory=list, max_length=100)
    place: str = Field(default="", max_length=32)
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)


def choices(db):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    people, places = {}, {}
    if "people" in tables:
        for row in db.execute("SELECT id,name,detail FROM people ORDER BY sort_name,sort_detail"):
            people[row["id"]] = " · ".join(filter(None, (row["name"], row["detail"])))
    if "places" in tables:
        places = dict(db.execute("SELECT id,name FROM places ORDER BY normalized"))
    return dict(people=people, places=places)


def stories(root, cards, edit, data=None):
    root = root.resolve()
    action = edit.action
    with database(root, data) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS stories (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS story_entries (
            id TEXT PRIMARY KEY, story TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
            day TEXT NOT NULL, body TEXT NOT NULL, people TEXT NOT NULL, place TEXT NOT NULL,
            collection TEXT, path TEXT, title TEXT)""")
        db.execute("BEGIN" if action in {"list", "show", "choices"} else "BEGIN IMMEDIATE")
        if action == "choices":
            return choices(db)
        if action == "list":
            return [dict(row) for row in db.execute("""SELECT s.*,count(e.id) AS count
                FROM stories s LEFT JOIN story_entries e ON s.id=e.story
                GROUP BY s.id ORDER BY s.name COLLATE NOCASE""")]
        key = edit.story
        version = uuid.uuid4().hex
        if action != "create":
            story = db.execute("SELECT * FROM stories WHERE id=?", (key,)).fetchone()
            if not story:
                raise HTTPException(404)
            if action == "show":
                refs = choices(db)
                rows = db.execute("""SELECT * FROM story_entries WHERE story=?
                    ORDER BY day='',day,rowid""", (key,)).fetchall()
                db.commit()
                pages = [row for row in rows if row["collection"] is not None]
                links = {item["id"]: item for item in describe(root, cards, story, pages)["items"]}
                entries = [dict(id=row["id"], day=row["day"], text=row["body"],
                                people=json.loads(row["people"]), place=row["place"],
                                page=links.get(row["id"])) for row in rows]
                return dict(story, entries=entries, **refs)
            if story["version"] != edit.version:
                raise HTTPException(409)
        if action == "delete":
            db.execute("DELETE FROM stories WHERE id=?", (key,))
            return {"deleted": True}
        if action in {"create", "rename"}:
            name = " ".join(edit.name.split())
            if not name:
                raise HTTPException(400)
            if action == "create":
                key = uuid.uuid4().hex
                db.execute("INSERT INTO stories VALUES (?,?,?)", (key, name, version))
            else:
                db.execute("UPDATE stories SET name=? WHERE id=?", (name, key))
        if action == "remove":
            if not db.execute("DELETE FROM story_entries WHERE story=? AND id=?", (key, edit.entry)).rowcount:
                raise HTTPException(404)
        if action in {"add", "edit"} or (action == "create" and edit.port):
            if edit.day:
                try:
                    if date.fromisoformat(edit.day).isoformat() != edit.day:
                        raise ValueError
                except ValueError:
                    raise HTTPException(400, "Invalid date")
            refs = choices(db)
            if set(edit.people) - refs["people"].keys() or (edit.place and edit.place not in refs["places"]):
                raise HTTPException(409)
            fields = (edit.day, edit.text.strip(), json.dumps(list(dict.fromkeys(edit.people))), edit.place)
            if action == "edit":
                row = db.execute("SELECT collection FROM story_entries WHERE story=? AND id=?",
                                 (key, edit.entry)).fetchone()
                if not row:
                    raise HTTPException(404)
                if row["collection"] is None and not edit.text.strip():
                    raise HTTPException(400)
                db.execute("UPDATE story_entries SET day=?,body=?,people=?,place=? WHERE story=? AND id=?",
                           (*fields, key, edit.entry))
            else:
                page = (None, None, None)
                if edit.port:
                    card = next((c for c in cards if c["port"] == edit.port), None)
                    collection, path = page_key(root, card, edit.path)
                    page = (collection, path, edit.title.strip() or path or card["title"])
                elif not edit.text.strip():
                    raise HTTPException(400)
                db.execute("INSERT INTO story_entries VALUES (?,?,?,?,?,?,?,?,?)",
                           (uuid.uuid4().hex, key, *fields, *page))
        db.execute("UPDATE stories SET version=? WHERE id=?", (version, key))
        return dict(id=key, version=version)
