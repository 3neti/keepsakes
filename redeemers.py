"""Join two frozen collections locally. Only masked numbers enter the viewer index."""
from collections import defaultdict
import json
import os
from pathlib import Path
import re

import timeline


def mobile(value):
    if isinstance(value, str):
        match = re.fullmatch(r"(?:0|[+]?63)(9[0-9]{9})", re.sub(r"[ ()-]", "", value))
        if match:
            return "0" + match[1]


def binding(card):
    return {key: card[key] for key in ("port", "identity", "timeline")}


def directory(root, cards):
    path = root/"timelines/unified-redeemers.json"
    try:
        data = json.loads(path.read_text())
        active = [binding(c) for c in cards if c.get("timeline")]
        if len(data["sources"]) == 2 and all(s in active for s in data["sources"]):
            return data
    except (OSError, KeyError, TypeError, ValueError):
        pass


def summary(rows):
    paid = [r for r in rows if r["amount"] is not None]
    dates = sorted(r["date"][:10] for r in paid)
    total = sum(r["amount"] for r in paid)
    return dict(count=len(rows), successes=len(paid), total=f"₱{total/100:,.2f}",
                start=dates[0] if dates else "", end=dates[-1] if dates else "")


def review_thumbnail(row):
    """Use only previews from this attempt's indexed evidence."""
    kind = next((k for k in ("selfie", "signature", "location") if k in row.get("evidence", [])), None)
    if not kind:
        return ""
    base, _, claim = row["url"].rpartition("redemptions/")
    if not re.fullmatch(r"/view/\d+/(?:primary/|commercial/)?", base) or claim != row["claim"] + "/":
        return ""
    image = f"assets/{row['voucher']}/{claim}{kind}-preview.png"
    return base + image if timeline.THUMB.fullmatch(image) else ""


def ledger(data):
    rows = [dict(row, mask=p["mask"], person=str(i))
            for i, p in enumerate(data["profiles"], 1) for row in p["rows"]]
    rows.extend(dict(row, mask="Unmatched", person="none") for row in data["unlinked"])
    rows.sort(key=lambda row: row["date"], reverse=True)
    return dict(rows=rows, totals=summary(rows), labels=sorted({r["label"] for r in rows}),
                statuses=sorted({r["status"] for r in rows}),
                numbers=sorted({(r["mask"], r["person"]) for r in rows if r["person"] != "none"}))


def build(testing, payout, folders):
    groups = defaultdict(list)
    unlinked, seen = [], set()
    sources = [(testing, "", "Testing"), (payout, "primary/", "Payout · Primary"),
               (payout, "commercial/", "Payout · Commercial")]
    for (card, prefix, label), folder in zip(sources, folders, strict=True):
        def read(name, key="records"):
            return json.loads((folder/(name+".json")).read_text())[key]

        base = card["url"] + prefix
        contacts = {r["reference"]: mobile(r["mobile"]) for r in read("redeemer-contacts")}
        codes = {r["reference"]: r["code_fingerprint"] for r in read("pay-codes", "pay_codes")}
        fingerprints = set(codes.values())
        if not all(fingerprints) or seen & fingerprints:
            raise ValueError("Overlapping or missing Pay Code fingerprints require review")
        seen.update(fingerprints)
        evidence = defaultdict(set)
        for item in read("claim-evidence"):
            match = re.fullmatch(r"snapshot/evidence/(pay-code-[0-9]+)/(claim-[0-9]+)/(selfie|signature|location)[.](jpg|png|webp)",
                                 item["archive_path"])
            if not match or match[3] != item["requirement"]:
                raise ValueError("Unrecognized claim evidence")
            evidence[match[1], match[2]].add(match[3])
        refs = set()
        for r in read("redemptions"):
            ref, person = r["reference"], r["redeemer"]
            if ref in refs or not re.fullmatch("claim-[0-9]+", ref) or r["voucher"] not in codes:
                raise ValueError("Invalid claim reference")
            refs.add(ref)
            amount = None
            if r["status"] == "succeeded":
                amount = r["disbursed_amount_minor"]
                if type(amount) is not int or r["currency"] != "PHP" or not r["completed_at"]:
                    raise ValueError("Incomplete successful claim")
            event = next(timeline.claims([r]))
            row = dict(date=event["date"].replace("T", " "), basis=event["basis"], status=r["status"],
                       evidence=sorted(evidence.pop((r["voucher"], ref), set())),
                       voucher=r["voucher"], code_url=base+"pay-codes/"+r["voucher"]+"/",
                       label=label, port=card["port"], claim=ref, url=base+event["path"], amount=amount)
            number = contacts.get(person)
            if number and re.fullmatch("redeemer-[0-9]+", person):
                row["profile"] = base+"redeemers/"+person+"/"
                groups[number].append(row)
            else:
                unlinked.append(row)

        if evidence:
            raise ValueError("Evidence outside claim inventory")

    profiles = []
    for number, rows in groups.items():
        rows.sort(key=lambda r: r["date"], reverse=True)
        links = {r["profile"]: r["label"] for r in rows}
        profiles.append(dict(mask=number[:4]+"•••"+number[-4:], rows=rows, links=links,
                             shared=len({r["port"] for r in rows}) > 1, **summary(rows)))
    profiles.sort(key=lambda p: (p["shared"], p["rows"][0]["date"]), reverse=True)
    unlinked.sort(key=lambda r: r["date"], reverse=True)
    return dict(sources=[binding(testing), binding(payout)], profiles=profiles,
                shared=sum(p["shared"] for p in profiles), unlinked=unlinked,
                linked=summary([r for rows in groups.values() for r in rows]))


if __name__ == "__main__":
    import argparse
    import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("testing", type=int)
    parser.add_argument("payout", type=int)
    parser.add_argument("snapshots", type=Path, nargs=2, help="Primary then commercial")
    args = parser.parse_args()
    os.umask(0o077)
    root = app.CATALOG.parent
    cards = {c["port"]: c for c in app.read_catalog(app.CATALOG, include_herd=True)}
    testing, payout = cards[args.testing], cards[args.payout]
    first = timeline.inside(root, testing["timeline"]["source"]).parent
    data = build(testing, payout, [first, *args.snapshots])
    for profile in data["profiles"]:
        for link in profile["links"]:
            _, _, port, path = link.split("/", 3)
            site = timeline.inside(root, cards[int(port)]["search"]).parent.parent
            if not (site/path/"index.html").is_file():
                raise ValueError("Missing source profile")
    timeline.write_index(root/"timelines/unified-redeemers.json", data)
    print(len(data["profiles"]), data["shared"], data["linked"], len(data["unlinked"]))
