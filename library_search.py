"""Search generated MkDocs documents without saving queries or another disk index."""
from html import unescape
import json
from pathlib import Path
import re
import sqlite3
import threading


def plain(value):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", value)).split())


def pages(path):
    grouped = {}
    for record in json.loads(path.read_text())["docs"]:
        route = record["location"].split("#", 1)[0]
        if (not re.fullmatch(r"[\w./ -]*", route) or route.startswith("/")
                or any(part in {".", ".."} for part in route.split("/"))):
            continue
        title = plain(record["title"])
        page = grouped.setdefault(route, [title, []])
        if title != page[0]:
            page[1].append(title)
        page[1].append(plain(record["text"]))
    for route, (title, paragraphs) in grouped.items():
        yield route, title, " ".join(paragraphs)


def sources(root, cards):
    for card in cards:
        if not card.get("search"):
            continue
        path = (root / card["search"]).resolve()
        if not path.is_relative_to(root.resolve()) or path.name != "search_index.json":
            raise ValueError("Invalid index path")
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            stamp = None
        yield card["port"], card["title"], path, stamp


class LibrarySearch:
    def __init__(self):
        self.lock = threading.Lock()
        self.signature = None
        self.db = None

    def close(self):
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None
                self.signature = None

    def rebuild(self, signature):
        db = sqlite3.connect(":memory:", check_same_thread=False)
        db.execute("pragma temp_store=memory")
        db.execute("create virtual table pages using fts5(title, body, port UNINDEXED, route UNINDEXED)")
        missing = []
        for port, title, path, _ in signature:
            try:
                rows = list(pages(path))
            except (ValueError, TypeError, OSError, KeyError, AttributeError):
                missing.append(title)
                continue
            db.executemany("insert into pages values (?,?,?,?)",
                           ((heading, body, port, route) for route, heading, body in rows))
        db.commit()
        if self.db is not None:
            self.db.close()
        self.db = db
        self.missing = missing
        self.signature = signature

    def query(self, root: Path, cards, query, port=0, offset=0):
        terms = re.findall(r"[^\W_]+", query, re.UNICODE)[:12]
        if not terms:
            return {"total": 0, "rows": [], "missing": []}
        # Only generated tokens reach MATCH. Never interpret user-supplied FTS syntax.
        expression = " AND ".join(f'"{word}"*' for word in terms)
        labels = {card["port"]: card["title"] for card in cards}
        signature = tuple(sources(root, cards))
        with self.lock:
            if signature != self.signature:
                self.rebuild(signature)
            where = " WHERE pages MATCH ? AND (?=0 OR port=?)"
            args = (expression, port, port)
            total = self.db.execute("SELECT count(*) FROM pages" + where, args).fetchone()[0]
            hits = self.db.execute(
                "SELECT port,route,title,snippet(pages,1,'','','…',22) FROM pages" + where +
                " ORDER BY bm25(pages,8,1),rowid LIMIT 15 OFFSET ?", (*args, offset))
            rows = [{"collection": labels[p], "url": f"/view/{p}/{route}",
                     "title": title or labels[p], "excerpt": excerpt[:320]}
                    for p, route, title, excerpt in hits]
            return {"total": total, "rows": rows, "missing": self.missing}
