"""Owner-curated identities and explicit, contextual page associations."""
from contextlib import closing
from datetime import date
import sqlite3
import uuid
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from personal import database, page_key
import timeline


class PersonEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["list", "show", "create", "edit", "delete", "link", "change", "unlink", "biography", "portrait"]
    birthday: str = Field(default="", max_length=10)
    relationship: str = Field(default="", max_length=120)
    memories: str = Field(default="", max_length=4000)
    person: str = Field(default="", max_length=32)
    version: str = Field(default="", max_length=32)
    name: str = Field(default="", max_length=100)
    detail: str = Field(default="", max_length=120)
    link: str = Field(default="", max_length=32)
    port: int = 0
    path: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)
    role: Literal["Related", "Pictured", "Conversation participant", "Signer", "Redeemer", "Issuer"] = "Related"
    note: str = Field(default="", max_length=1000)


def people(root, cards, edit, data=None):
    root = root.resolve()
    action = edit.action
    page = None
    if action == "link" or edit.port:
        card = next((c for c in cards if c["port"] == edit.port), None)
        page = page_key(root, card, edit.path)
    with database(root, data) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("""CREATE TABLE IF NOT EXISTS people (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, detail TEXT NOT NULL,
            sort_name TEXT NOT NULL, sort_detail TEXT NOT NULL, version TEXT NOT NULL,
            UNIQUE(sort_name,sort_detail))""")
        db.execute("""CREATE TABLE IF NOT EXISTS person_links (
            id TEXT PRIMARY KEY, person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
            collection TEXT NOT NULL, path TEXT NOT NULL, title TEXT NOT NULL,
            role TEXT NOT NULL, note TEXT NOT NULL, UNIQUE(person,collection,path))""")
        db.execute("""CREATE TABLE IF NOT EXISTS biographies (
            person TEXT PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
            birthday TEXT NOT NULL DEFAULT '', relationship TEXT NOT NULL DEFAULT '',
            memories TEXT NOT NULL DEFAULT '', portrait TEXT REFERENCES person_links(id) ON DELETE SET NULL)""")
        db.execute("BEGIN" if action in {"list", "show"} else "BEGIN IMMEDIATE")
        if action == "list":
            profiles = [dict(row) for row in db.execute("""
                SELECT p.id,p.name,p.detail,p.version,count(l.id) AS count,
                    max(CASE WHEN l.collection=? AND l.path=? THEN l.role END) AS linked
                FROM people p LEFT JOIN person_links l ON p.id=l.person
                GROUP BY p.id ORDER BY p.sort_name,p.sort_detail""", page or (None, None))]
            if not page:
                portraits = db.execute("""SELECT l.* FROM person_links l JOIN biographies b
                                          ON b.portrait=l.id AND b.person=l.person""").fetchall()
                db.commit()
                previews = {row["person"]: item["thumb"] for row, item in
                            zip(portraits, describe(root, cards, portraits))}
                for profile in profiles:
                    profile["thumb"] = previews.get(profile["id"], "")
            return profiles
        person = edit.person
        version = uuid.uuid4().hex
        if action != "create":
            row = db.execute("SELECT id,name,detail,version FROM people WHERE id=?", (person,)).fetchone()
            if not row:
                raise HTTPException(404)
            if action == "show":
                links = db.execute("SELECT * FROM person_links WHERE person=? ORDER BY rowid DESC",
                                   (person,)).fetchall()
                bio = db.execute("SELECT birthday,relationship,memories,portrait FROM biographies WHERE person=?",
                                 (person,)).fetchone()
                db.commit()
                return dict(row, biography=dict(bio) if bio else {}, links=describe(root, cards, links))
            if row["version"] != edit.version:
                raise HTTPException(409, "Stale profile")
        if action == "biography":
            if edit.birthday:
                try:
                    birthday = date.fromisoformat(edit.birthday)
                except ValueError:
                    raise HTTPException(400, "Invalid birthday")
                if birthday.isoformat() != edit.birthday or birthday > date.today():
                    raise HTTPException(400, "Invalid birthday")
            db.execute("""INSERT INTO biographies(person,birthday,relationship,memories) VALUES (?,?,?,?)
                          ON CONFLICT(person) DO UPDATE SET birthday=excluded.birthday,
                          relationship=excluded.relationship,memories=excluded.memories""",
                       (person, edit.birthday, edit.relationship.strip(), edit.memories.strip()))
        if action == "portrait":
            if edit.link:
                source = db.execute("SELECT * FROM person_links WHERE person=? AND id=?",
                                    (person, edit.link)).fetchone()
                if not source or not describe(root, cards, [source])[0]["thumb"]:
                    raise HTTPException(404)
            db.execute("""INSERT INTO biographies(person,portrait) VALUES (?,?)
                          ON CONFLICT(person) DO UPDATE SET portrait=excluded.portrait""",
                       (person, edit.link or None))
        if action == "delete":
            db.execute("DELETE FROM people WHERE id=?", (person,))
            return {"deleted": True}
        if action in {"create", "edit"}:
            name = " ".join(edit.name.split())
            detail = " ".join(edit.detail.split())
            if not name:
                raise HTTPException(400)
            fields = (name, detail, name.casefold(), detail.casefold())
            try:
                if action == "create":
                    person = uuid.uuid4().hex
                    db.execute("INSERT INTO people VALUES (?,?,?,?,?,?)", (person, *fields, version))
                else:
                    db.execute("UPDATE people SET name=?,detail=?,sort_name=?,sort_detail=? WHERE id=?",
                               (*fields, person))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Duplicate profile")
        if action == "link" or (action == "create" and page):
            title = edit.title.strip() or page[1] or card["title"]
            try:
                db.execute("INSERT INTO person_links VALUES (?,?,?,?,?,?,?)",
                           (uuid.uuid4().hex, person, *page, title, edit.role, edit.note.strip()))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Already linked")
        if action in {"change", "unlink"}:
            if action == "change":
                result = db.execute("UPDATE person_links SET role=?,note=? WHERE person=? AND id=?",
                                    (edit.role, edit.note.strip(), person, edit.link))
            else:
                result = db.execute("DELETE FROM person_links WHERE person=? AND id=?", (person, edit.link))
            if not result.rowcount:
                raise HTTPException(404)
        db.execute("UPDATE people SET version=? WHERE id=?", (version, person))
        return dict(id=person, version=version)


def describe(root, cards, links):
    catalog = {card["identity"]: card for card in cards}
    events, _ = timeline.entries(root, cards) if links else ([], [])
    context = {item["url"]: item for item in events}
    items = []
    for link in links:
        card = catalog.get(link["collection"])
        try:
            _, path = page_key(root, card, link["path"])
            url = card["url"] + path
        except (HTTPException, OSError):
            url = ""
        event = context.get(url, {})
        items.append(dict(id=link["id"], title=link["title"], note=link["note"], role=link["role"],
                          url=url, thumb=event.get("thumb", ""), large=event.get("large", ""), date=event.get("date", ""),
                          basis=event.get("basis", ""), collection=card["title"] if card else "Unavailable collection"))
    return items


def birthdays(data, today, prefix=None):
    file = data / "personal.sqlite3"
    if file.is_symlink():
        raise OSError("Invalid personal database")
    if not file.exists():
        return []
    with closing(sqlite3.connect(file.absolute().as_uri() + "?mode=ro", uri=True, timeout=0.5)) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='biographies'").fetchone():
            return []
        return db.execute("""SELECT p.id,p.name,p.detail,substr(b.birthday,9) AS day FROM people p JOIN biographies b ON b.person=p.id
                             WHERE substr(b.birthday,6) LIKE ? AND b.birthday<=?
                             ORDER BY p.sort_name,p.sort_detail""",
                          (prefix or today.isoformat()[5:], today.isoformat())).fetchall()
