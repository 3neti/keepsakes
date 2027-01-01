"""Project private import receipts onto the existing Photo Memories gallery."""
from datetime import date
import hashlib
import json
import re

from timeline import CATEGORIES, inside


def items(rows, batches):
    # Receipt order breaks ties between batches added on the same day.
    membership = {}
    for number, batch in enumerate(batches):
        day = date.fromisoformat(batch["day"]).isoformat()
        for token in batch["members"]:
            if token in membership:
                raise ValueError("Ambiguous import batch")
            membership[token] = (day, number, batch["label"])
    result = []
    for row in rows:
        if not re.fullmatch("[a-f0-9]{12}", row["id"]):
            raise ValueError("Invalid photo ID")
        token = hashlib.sha256(row["sha"].encode()).hexdigest()
        day, batch, label = membership.get(token, ("", -1, "Unknown import"))
        captured = row["day"] if row["basis"] == "Camera timestamp" else ""
        result.append(dict(id=row["id"], cat=row["cat"], added=day, batch=str(batch),
                           label=label, captured=captured, kind=CATEGORIES[row["cat"]]))
    result.sort(key=lambda x: (x["added"], int(x["batch"])), reverse=True)
    for item in result:
        item["new"] = bool(item["added"]) and item["batch"] == result[0]["batch"]
    return result


def filter_items(records, query):
    mode = query.get("date", "added")
    if mode not in ("added", "captured", "unknown"):
        raise ValueError("Invalid date filter")
    start, end = query.get("from", ""), query.get("to", "")
    for value in (start, end):
        if value and date.fromisoformat(value).isoformat() != value:
            raise ValueError("Invalid date")
    if start and end and start > end:
        raise ValueError("Reversed dates")
    for item in records:
        if any(query.get(k) and query[k] != item[k] for k in ("cat", "batch")):
            continue
        if mode == "unknown":
            if item["captured"]:
                continue
        else:
            value = item[mode]
            if (mode == "captured" and not value) or (start and value < start) or (end and (not value or value > end)):
                continue
        yield item


def enhance(content, root, data, card, path, query, templates):
    spec = card.get("timeline") or {}
    if spec.get("kind") != "album" or b"<article " not in content:
        return content
    increments = getattr(getattr(root, "viewer", None), "receipts", [])
    try:
        try:
            receipt = json.loads((data / "recovery/photo-imports.json").read_text())
        except FileNotFoundError:
            if not increments:
                return content
            receipt = {"source": spec["source"], "batches": []}
        if receipt["source"] != spec["source"]:
            return content
        records = items(json.loads(inside(root, spec["source"]).read_text()), receipt["batches"] + increments)
    except (OSError, ValueError, KeyError, TypeError):
        return content
    if not records:
        return content
    url = card["url"] + "photos/"
    recent = path in ("photos/", "photos/index.html") and query.get("recent") == "1"
    error = ""
    visible = []
    if recent:
        try:
            visible = list(filter_items(records, query))
        except ValueError:
            error = "Choose a valid date range with the start on or before the end."
    current = next((x for x in records if path in (f"item/{x['id']}/", f"item/{x['id']}/index.html")), None)
    batches = {x["batch"]: x["label"] for x in records}
    fragment = templates.get_template("imports.html").render(
        url=url, recent=recent, query=query, visible=visible, error=error, total=len(records),
        categories=CATEGORIES, batches=batches, latest=records[0], current=current)
    text = content.decode()
    if recent:
        text = re.sub(r"<title>.*?</title>", "<title>Recently Added · Photo Memories</title>", text, count=1, flags=re.S)
        text = re.sub(r"(<article [^>]*>).*?</article>", lambda m: m[1] + fragment + "</article>", text, count=1, flags=re.S)
    else:
        latest = {x["id"] for x in records if x["new"]}
        def badge(match):
            return match[0] + ('<b class="ks-new">New</b>' if match[1] in latest else '')
        text = re.sub(r'<a [^>]*href="[^"]*item/([a-f0-9]{12})/"[^>]*>', badge, text)
        text = re.sub(r"<article [^>]*>", lambda m: m[0] + fragment, text, count=1)
    return text.replace("</head>", '<link rel="stylesheet" href="/static/imports.css">'
                        '<script defer src="/static/imports.js"></script></head>', 1).encode()
