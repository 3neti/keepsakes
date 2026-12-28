"""Build aggregate dashboard indexes offline. Never publish source records."""
from collections import Counter
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import timeline
import periods
import stamps


def summarize(folder):
    def read(name):
        return json.loads((folder / (name + ".json")).read_text())

    records = read("redemptions")["records"]
    paid = [row for row in records if row["status"] == "succeeded"]
    amounts = [row for row in paid if row.get("disbursed_amount_minor") is not None]
    if any(row["currency"] != "PHP" for row in amounts):
        raise ValueError("Expected PHP disbursements")
    images = Counter(row["requirement"] for row in read("claim-evidence")["records"])
    contacts = {row["mobile"] for row in read("redeemer-contacts")["records"]}
    counts = dict(codes=len(read("pay-codes")["pay_codes"]), claims=len(records),
                  succeeded=len(paid), minor=sum(row["disbursed_amount_minor"] for row in amounts),
                  selfie=images["selfie"], signature=images["signature"], location=images["location"])
    return counts, contacts


def build(root, card, folders):
    expected = ["primary", "commercial"] if card["timeline"]["kind"] == "paired" else [""]
    if list(folders) != expected:
        raise ValueError("Unexpected source layout")
    site = timeline.inside(root, card["search"]).parent.parent
    events, missing = timeline.entries(root, [card])
    if missing:
        raise ValueError("Build the timeline first")
    totals, numbers, summaries = Counter(), set(), {}
    for source, folder in folders.items():
        counts, phones = summarize(folder)
        if not (site/source/"index.html").is_file():
            raise ValueError("Missing source overview")
        totals.update(counts)
        numbers.update(phones)
        summaries[source] = dict(counts, mobiles=len(phones))
    summaries[""] = dict(totals, mobiles=len(numbers))
    for source, summary in summaries.items():
        prefix = card["url"] + (source + "/" if source else "")
        rows = [event for event in events if event["url"].startswith(prefix)]
        if len(rows) != summary["claims"]:
            raise ValueError("Timeline and archive counts disagree")
        summary["recent"] = [{k: row[k] for k in ("title", "date", "status", "url", "thumb")}
                             for row in rows[:4]]
    return dict(identity=card["identity"], timeline=card["timeline"], summaries=summaries)


def index(root, card):
    return timeline.index_path(root, card).with_suffix(".redemption.json")


SECTIONS = {
    "pay-codes": "Pay Codes", "redemptions": "Redemptions", "summary": "Disbursements",
    "issuers": "Issuers", "redeemers": "Redeemers", "selfie": "Selfies",
    "signature": "Signatures", "location": "Location maps", "stamps": "Stamps",
    "messages": "Messages", "destinations": "Destinations", "splashes": "Splashes",
    "integrity": "Integrity & omissions",
}


def directory_index(root, card):
    return index(root, card).with_suffix(".directories.json")


def directories(root, card):
    if not card.get("herd_site") or (card.get("timeline") or {}).get("kind") != "paired":
        return {}
    try:
        data = json.loads(directory_index(root, card).read_text())
        if data["identity"] == card["identity"] and data["timeline"] == card["timeline"]:
            return {slug: digest for slug, digest in data["hashes"].items()
                    if slug in SECTIONS and re.fullmatch("[0-9a-f]{64}", digest)}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return {}


def combined_page(root, card, path):
    slug = path.removesuffix("index.html").removesuffix("/")
    if path in ("stamp-museum/", "stamp-museum/index.html") and stamps.museum(root, card):
        slug, path = "stamps", "stamps/"
    if slug not in SECTIONS or path not in (slug + "/", slug + "/index.html"):
        return None
    digest = directories(root, card).get(slug)
    if digest:
        file = directory_index(root, card).with_name(digest + ".html")
        if file.is_file() and not file.is_symlink():
            content = file.read_bytes()
            if hashlib.sha256(content).hexdigest() == digest:
                return content
    return None


def rider_index(root, card):
    return index(root, card).with_suffix(".riders.json")


def rider_record(article, code):
    """Only reuse text already displayed by the privacy-checked offline viewer."""
    record = {}
    section = article.select_one("#rider-experience")
    if not section:
        return record
    for paragraph in section.find_next_siblings("p"):
        text = paragraph.get_text(" ", strip=True)
        if text.startswith("Design · "):
            design, _, version = text.removeprefix("Design · ").partition(" · Version ")
            if design and design != "Not recorded":
                record["design"] = design
                if version.isdigit():
                    record["version"] = version
        if not paragraph.strong or text not in ("Message", "Splash content", "Destination"):
            continue
        value = paragraph.find_next_sibling()
        if not value or value.name != "p":
            continue
        value = value.get_text(" ", strip=True)
        if text == "Message":
            record["message"] = value
        elif text == "Splash content":
            record["splashConfigured"] = True
        else:
            record["domain"] = "Recorded URL"
            try:
                url = urlsplit(value)
                if url.scheme in ("http", "https") and url.hostname:
                    record["domain"] = url.hostname
            except ValueError:
                pass
    for image in article.select("img.evidence-preview[src]"):
        for kind in ("splashes", "stamps"):
            if image["src"].endswith(f"/assets/{kind}/{code}-preview.png"):
                record[kind] = True
    return record


def publish_riders(root, card, summaries):
    from bs4 import BeautifulSoup
    site = timeline.inside(root, card["search"]).parent.parent
    records = {}
    for source in (["primary", "commercial"] if card["timeline"]["kind"] == "paired" else [""]):
        pages = list((site/source/"pay-codes").glob("pay-code-*/index.html"))
        if len(pages) != summaries[source]["codes"]:
            raise ValueError("Unexpected Pay Code page count")
        for page in pages:
            code = page.parent.name
            record = rider_record(BeautifulSoup(page.read_text(), "html.parser").article, code)
            for kind in ("splashes", "stamps"):
                if record.get(kind) and not (site/source/"assets"/kind/(code+"-preview.png")).is_file():
                    raise ValueError("Missing artwork preview")
            records[page.parent.relative_to(site).as_posix() + "/"] = record
    timeline.write_index(rider_index(root, card), dict(identity=card["identity"], timeline=card["timeline"],
                                                       records=records))


def previews(root, card):
    try:
        path = timeline.inside(root, f"timelines/rider-previews/{card['port']}.json")
        data = json.loads(path.read_text())
        if data["identity"] == card["identity"] and data["timeline"] == card["timeline"]:
            return data["records"]
    except (ValueError, OSError, TypeError, KeyError):
        pass
    return {}


def preview_bytes(root, card, path):
    match = re.fullmatch(r"rider-previews/([0-9a-f]{64})[.]png", path)
    if not match:
        return None
    digest = match[1]
    try:
        if any(digest in (row.get("image"), row.get("icon")) for row in previews(root, card).values()):
            file = timeline.inside(root, "timelines/" + path)
            if file.stat().st_size <= 1024*1024:
                body = file.read_bytes()
                if body.startswith(b"\x89PNG\r\n\x1a\n") and hashlib.sha256(body).hexdigest() == digest:
                    return body
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def page_riders(root, card, path, content):
    if not re.fullmatch(r"(?:(?:primary|commercial)/)?(?:redeemers|issuers|pay-codes|redemptions|stamps|destinations)/.*", path):
        return {}
    try:
        data = json.loads(rider_index(root, card).read_text())
        if data["identity"] != card["identity"] or data["timeline"] != card["timeline"]:
            return {}
        targets = {path.removesuffix("index.html")}
        for href in re.findall(rb'<a [^>]*href="([./a-z0-9-]+/)"', content):
            targets.add(urljoin("/" + path, href.decode()).lstrip("/"))
        records = {key: data["records"][key] for key in targets if key in data["records"]}
        snapshots = previews(root, card)
        for key, record in records.items():
            if record.get("domain") and snapshots.get(key, {}).get("domain") == record["domain"]:
                record["preview"] = snapshots[key]
        supplement = stamps.load(root, card)
        if supplement:
            for key, record in records.items():
                digest = supplement["links"].get(key)
                if digest and digest in supplement["media"]:
                    record["stampImage"] = digest
        return records
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}


def display(root, card, path, content=b""):
    base = card["presentation"]
    if base["layout"] != "journal" or (card.get("timeline") or {}).get("kind") not in ("claims", "paired"):
        return base
    try:
        data = json.loads(index(root, card).read_text())
        if data["identity"] != card["identity"] or data["timeline"] != card["timeline"]:
            return base
        summaries = data["summaries"]
        source = path.partition("/")[0] if "/" in path else ""
        overview = path in ("", "index.html", source + "/", source + "/index.html")
        options = dict(title=card["title"], directories=list(directories(root, card)), paired=card["timeline"]["kind"] == "paired",
                       summary=summaries.get(source) if overview else None)
        museum = stamps.museum(root, card)
        options["hasMuseum"] = bool(museum)
        options["museum"] = bool(museum) and source == "stamp-museum"
        options["riders"] = museum if options["museum"] else page_riders(root, card, path, content)
        return dict(base, sections={}, redemption=options)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return base


if __name__ == "__main__":
    import argparse
    import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("snapshots", type=Path, nargs="+", help="Single snapshot or primary then commercial")
    args = parser.parse_args()
    os.umask(0o077)
    card, = [c for c in app.read_catalog(app.CATALOG, include_herd=True) if c["port"] == args.port]
    sources = {"claims": [""], "paired": ["primary", "commercial"]}[card["timeline"]["kind"]]
    root = app.CATALOG.parent
    result = build(root, card, dict(zip(sources, args.snapshots, strict=True)))
    periods.publish(root, card, periods.archive_pages(dict(zip(sources, args.snapshots, strict=True))))
    publish_riders(root, card, result["summaries"])
    timeline.write_index(index(root, card), result)
    print({key: value for key, value in result["summaries"][""].items() if key != "recent"})
