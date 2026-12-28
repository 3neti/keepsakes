"""Inclusive Manila dates for the successful payments behind each displayed total."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import json
import os
import re
from pathlib import Path
from zoneinfo import ZoneInfo

import timeline


def period(rows):
    if not rows:
        return None
    dates = [day for day, _ in rows]
    first, last = min(dates), max(dates)

    def label(day):
        return f"{day.day} {day:%b %Y}"

    text = f"from {label(first)} to {label(last)}" if first != last else f"on {label(first)}"
    return dict(minor=sum(value for _, value in rows), text=text)


def claims(records):
    groups = defaultdict(list)
    for row in records:
        if row["status"] != "succeeded" or row.get("disbursed_amount_minor") is None or not row.get("currency"):
            continue
        if row["currency"] != "PHP":
            raise ValueError("Expected PHP")
        completed = datetime.fromisoformat(row["completed_at"])
        if completed.tzinfo is None:
            raise ValueError("Missing completion timezone")
        day = completed.astimezone(ZoneInfo("Asia/Manila")).date()
        payment = (day, row["disbursed_amount_minor"])
        groups["total"].append(payment)
        groups[day.strftime("%Y-%m")].append(payment)
        groups[row.get("settlement_mode") or "Not recorded"].append(payment)
        if row.get("redeemer"):
            groups[row["redeemer"]].append(payment)
    return groups


def archive_pages(folders):
    pages = {}
    combined = []
    for source, folder in folders.items():
        records = json.loads((folder/"redemptions.json").read_text())["records"]
        groups = claims(records)
        combined.extend(groups["total"])
        base = source + "/" if source else ""
        report = {key: period(rows) for key, rows in groups.items() if not key.startswith("redeemer-")}
        pages[base] = report
        pages[base+"summary/"] = report
        people = {}
        for key, rows in groups.items():
            if key.startswith("redeemer-"):
                path = base+"redeemers/"+key+"/"
                people[path] = period(rows)
                pages[path] = {"total": people[path]}
        pages[base+"redeemers/"] = people
        if source:
            pages.setdefault("redeemers/", {}).update(people)
            pages.setdefault("summary/", {})[source] = report
    if "" not in folders:
        pages[""] = {"total": period(combined)}
    return pages


def legacy_pages(site):
    from bs4 import BeautifulSoup

    def rows(section):
        return BeautifulSoup((site/section/"index.html").read_text(), "html.parser").select("article tbody tr")

    def route(link, section):
        name = Path(link["href"]).name
        if not re.fullmatch("v[0-9]+" if section == "vouchers" else "p[0-9]+", name):
            raise ValueError("Unknown legacy record")
        return f"{section}/{name}/"

    vouchers, people = defaultdict(list), defaultdict(list)
    for row in rows("payouts"):
        cells = [cell.get_text(strip=True) for cell in row.select("td")]
        if cells[2] != "success":
            continue
        amount = Decimal(cells[3].replace("₱", "").replace(",", ""))
        day = datetime.strptime(cells[4], "%d %b %Y · %H:%M").date()
        vouchers[route(row.a, "vouchers")].append((day, int(amount*100)))
    by_voucher = {key: period(values) for key, values in vouchers.items()}
    pages = {"payouts/": {"total": period([v for batch in vouchers.values() for v in batch])},
             "redemptions/": by_voucher, "timeline/": by_voucher}
    for row in rows("redemptions"):
        voucher, person = row.select("a")
        people[route(person, "people")].extend(vouchers.get(route(voucher, "vouchers"), []))
    pages["people/"] = {key: period(values) for key, values in people.items()}
    for key, values in people.items():
        pages[key] = {"total": period(values)}
        for row in rows(key):
            ref = route(row.a, "vouchers")
            pages[key][ref] = by_voucher.get(ref)
    for key, span in by_voucher.items():
        pages[key] = {"total": span}
    return pages


def index(root, card):
    return timeline.index_path(root, card).with_suffix(".periods.json")


def publish(root, card, pages):
    index(root, card).parent.mkdir(mode=0o700, exist_ok=True)
    timeline.write_index(index(root, card), dict(identity=card["identity"], timeline=card["timeline"], pages=pages))


def lookup(root, card, path):
    if (card.get("timeline") or {}).get("kind") not in ("claims", "paired", "vouchers"):
        return None
    route = path.removesuffix("index.html")
    if not re.fullmatch(r"(?:(?:primary|commercial)/)?(?:summary/|redeemers/(?:redeemer-\d+/)?)?"
                        r"|payouts/|people/(?:p\d+/)?|vouchers/v\d+/|timeline/|redemptions/", route):
        return None
    try:
        data = json.loads(index(root, card).read_text())
        if data["identity"] == card["identity"] and data["timeline"] == card["timeline"]:
            return data["pages"].get(route)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


if __name__ == "__main__":
    import app
    os.umask(0o077)
    for card in app.read_catalog(app.CATALOG, include_herd=True):
        if (card.get("timeline") or {}).get("kind") == "vouchers":
            root = app.CATALOG.parent
            publish(root, card, legacy_pages(timeline.inside(root, card["search"]).parent.parent))
