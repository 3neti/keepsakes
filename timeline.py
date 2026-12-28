"""Build minimal, local timeline indexes from frozen archives. No media downloads."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

CATEGORIES = dict(photos="Photograph", videos="Video", signatures="Signature",
                  mosaic="Mosaic", screens="Screenshot", chats="Conversation", review="Needs review")
KINDS = {"album", "claims", "vouchers", "paired"}
ROUTE = re.compile(r"(?:item/[0-9a-f]{12}|(?:(?:primary|commercial)/)?redemptions/claim-\d+|vouchers/v\d+)/")
THUMB = re.compile(r"(?:thumbs/[0-9a-f]{12}\.jpg|images/thumbnails/[0-9a-f]{64}\.jpg|"
                   r"(?:(?:primary|commercial)/)?assets/pay-code-\d+/claim-\d+/[a-z-]+-preview\.png)")


def inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Timeline source outside collection storage")
    return path


def album(records):
    for row in records:
        key = row["id"]
        day = row["day"]
        if day == "Undated":
            stamp, basis = "", "Undated"
        else:
            basis = {"Camera timestamp": "Camera", "File modified · Manila": "File modified",
                     "Manual date": "Manual date"}[row["basis"]]
            stamp = day + "T" + (row["time"] if basis != "Manual date" else "00:00:00")
        yield dict(date=stamp, basis=basis, title=CATEGORIES[row["cat"]],
                   path=f"item/{key}/", image=f"thumbs/{key}.jpg", status="")


def claims(records):
    for row in records:
        complete = row.get("completed_at")
        observed = datetime.fromisoformat(complete or row["attempted_at"])
        if observed.tzinfo is None:
            raise ValueError("Missing claim timezone")
        stamp = observed.astimezone(ZoneInfo("Asia/Manila")).replace(tzinfo=None).isoformat(timespec="seconds")
        ref = row["reference"]
        yield dict(date=stamp, basis="Completed" if complete else "Attempted", title=ref,
                   path=f"redemptions/{ref}/", image="", status=row["status"])


def paired_claims(records):
    for record in records:
        source = record["source"]
        if source not in ("primary", "commercial"):
            raise ValueError("Unknown claim source")
        item = next(claims([record]))
        item["path"] = source + "/" + item["path"]
        item["title"] = source.title() + " · " + item["title"]
        yield item


def vouchers(document):
    from bs4 import BeautifulSoup
    table = BeautifulSoup(document, "html.parser").select_one("article table")
    if table is None or [h.get_text(strip=True) for h in table.select("th")][:2] != ["Voucher", "Redeemed"]:
        raise ValueError("Unrecognized voucher table")
    for row in table.select("tbody tr"):
        cells = row.select("td")
        target = urljoin("/redemptions/", cells[0].a["href"])
        stamp = datetime.strptime(cells[1].get_text(strip=True), "%d %b %Y · %H:%M")
        yield dict(date=stamp.isoformat(), basis="Redeemed", title="Voucher " + Path(target).name,
                   path=target.removeprefix("/"), image="", status="")


def original_paths(thumb):
    if not THUMB.fullmatch(thumb):
        return set()
    if thumb.startswith("thumbs/"):
        return {thumb.replace("thumbs/", "previews/")}
    stem = thumb.replace("images/thumbnails/", "images/originals/").rsplit(".", 1)[0].removesuffix("-preview")
    return {stem + ext for ext in (".png", ".jpg", ".jpeg", ".webp")}


def same_directory(path, profile):
    prefix = path.partition("redemptions/")[0]
    if path.startswith("vouchers/"):
        return bool(re.fullmatch(r"people/p[0-9]+/", profile))
    return bool(re.fullmatch(re.escape(prefix) + r"redeemers/redeemer-[0-9]+/", profile))


def record_context(root, card, path):
    route = path.removesuffix("index.html")
    kind = (card.get("timeline") or {}).get("kind")
    if kind not in ("claims", "paired", "vouchers") or not ROUTE.fullmatch(route) or route.startswith("item/"):
        return None
    legacy = route.startswith("vouchers/")
    if legacy != (kind == "vouchers"):
        return None
    context = dict(legacy=legacy, title=card["title"], related=[])
    try:
        index = json.loads(index_path(root, card).read_text())
        if index["identity"] != card["identity"] or index["source"] != card["timeline"]:
            return context
        event = next((r for r in index["events"] if r["path"] == route), None)
        if not event:
            return context
        validate(event)
        context.update(date=event["date"], basis=event["basis"])
        profile = event.get("profile")
        if not profile or not same_directory(route, profile):
            return context
        peers = [row for row in index["events"] if row.get("profile") == profile
                 and row["path"] != route and same_directory(row["path"], profile)]
        when = datetime.fromisoformat(event["date"])
        peers.sort(key=lambda r: abs(datetime.fromisoformat(r["date"]) - when))
        related = []
        for row in peers[:4]:
            validate(row)
            related.append(dict(path=row["path"], date=row["date"], status=row["status"]))
        context.update(profile=profile, related=related)
    except (OSError, TypeError, ValueError, AttributeError, KeyError):
        pass
    return context


def validate(row):
    if row["basis"] not in ("Undated", "Camera", "File modified", "Manual date", "Completed", "Attempted", "Redeemed"):
        raise ValueError("Unrecognized date source")
    if not ROUTE.fullmatch(row["path"]) or (row["image"] and not THUMB.fullmatch(row["image"])):
        raise ValueError("Invalid timeline destination")
    if row.get("large") and row["large"] not in original_paths(row["image"]):
        raise ValueError("Image does not match archived thumbnail")
    if row["date"]:
        datetime.strptime(row["date"], "%Y-%m-%dT%H:%M:%S")
    elif row["basis"] != "Undated":
        raise ValueError("Missing timeline date")


def build(root, card):
    from bs4 import BeautifulSoup
    spec = card["timeline"]
    site = inside(root, card["search"]).parent.parent
    kind = spec["kind"]
    source = inside(root, spec["source"]).read_text()
    if kind == "album":
        records = album(json.loads(source))
    elif kind == "claims":
        records = claims(json.loads(source)["records"])
    elif kind == "paired":
        records = paired_claims(json.loads(source)["records"])
    elif kind == "vouchers":
        records = vouchers(source)
    else:
        raise ValueError("Unknown timeline source")
    result = []
    seen = set()
    for item in records:
        validate(item)
        path = item["path"]
        page = inside(site, path + "index.html")
        if not page.is_file() or path in seen:
            raise ValueError("Missing or duplicate timeline page")
        seen.add(path)
        if kind != "album":
            doc = BeautifulSoup(page.read_text(), "html.parser")
            profiles = {urljoin("/" + path, a["href"]).removeprefix("/")
                        for a in doc.select("article p a[href]")}
            profiles = {ref for ref in profiles if same_directory(path, ref)}
            if len(profiles) == 1:
                item["profile"] = profiles.pop()
            for img in doc.select("article img[src]"):
                thumb = urljoin("/" + path, img["src"]).removeprefix("/")
                if THUMB.fullmatch(thumb):
                    item["image"] = thumb
                    candidates = original_paths(thumb)
                    matches = {urljoin("/" + path, a["href"]).removeprefix("/")
                               for a in doc.select("article a[href]")}
                    originals = matches & candidates
                    if len(originals) == 1:
                        item["large"] = originals.pop()
                    break
        if item["image"] and not inside(site, item["image"]).is_file():
            raise ValueError("Missing local preview")
        result.append(item)
    if not result:
        raise ValueError("Empty timeline")
    return result


def index_path(root, card):
    return inside(root, f'timelines/{card["port"]}.json')


def save(root, card, rows):
    path = index_path(root, card)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    metadata = dict(identity=card["identity"], source=card["timeline"])
    if card["timeline"]["kind"] == "paired":
        points = json.loads(inside(root, card["timeline"]["source"]).read_text())["points"]
        if points.keys() - {row["path"] for row in rows}:
            raise ValueError("Missing mapped claim")
        for pair in points.values():
            if len(pair) != 2 or any(type(n) not in (float, int) or not -limit <= n <= limit
                                     or n != round(n, 3) for n, limit in zip(pair, (90, 180))):
                raise ValueError("Expected approximate coordinates")
        write_index(path.with_suffix(".locations.json"), dict(metadata, points=points))
    write_index(path, dict(metadata, events=rows))


def write_index(path, data):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        json.dump(data, tmp)
    os.replace(tmp.name, path)


def entries(root, cards):
    events, unavailable = [], []
    for card in cards:
        if not card.get("timeline"):
            continue
        try:
            data = json.loads(index_path(root, card).read_text())
            if not data["events"] or data["identity"] != card["identity"] or data["source"] != card["timeline"]:
                raise ValueError("Stale timeline")
            batch = []
            for row in data["events"]:
                validate(row)
                batch.append(dict(port=card["port"], collection=card["title"], date=row["date"],
                                  basis=row["basis"], title=row["title"], status=row["status"],
                                  url=card["url"] + row["path"],
                                  large=card["url"] + row["large"] if row.get("large") else "",
                                  thumb=card["url"] + row["image"] if row["image"] else ""))
            events.extend(batch)
        except (OSError, TypeError, KeyError, ValueError):
            unavailable.append(card["title"])
    return sorted(events, key=lambda event: event["date"], reverse=True), unavailable


def locations(root, cards):
    groups = {}
    unavailable = []
    for card in cards:
        try:
            path = inside(root, f'timelines/{card["port"]}.locations.json')
            data = json.loads(path.read_text())
            if data["identity"] != card["identity"] or data["source"] != card["timeline"]:
                raise ValueError("Stale map")
            events, missing = entries(root, [card])
            if missing:
                raise ValueError("Missing timeline")
            by_url = {event["url"]: event for event in events}
            batch = []
            for route, pair in data["points"].items():
                if (not isinstance(pair, list) or len(pair) != 2 or
                        not all(type(n) in (float, int) and -limit <= n <= limit
                                for n, limit in zip(pair, (90, 180)))):
                    raise ValueError("Invalid coordinates")
                batch.append((tuple(round(n, 3) for n in pair), by_url[card["url"] + route]))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            unavailable.append(card["title"])
            continue
        for point, event in batch:
            groups.setdefault(point, []).append(event)
    return groups, unavailable


if __name__ == "__main__":
    import app
    os.umask(0o077)
    for card in app.read_catalog(app.CATALOG, counts=False, include_herd=True):
        if card["timeline"]:
            rows = build(app.CATALOG.parent, card)
            save(app.CATALOG.parent, card, rows)
            print(card["port"], len(rows), "entries,", sum(bool(r["image"]) for r in rows), "previews")
