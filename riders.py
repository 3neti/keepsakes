"""Project archived Rider content and dated local previews into an offline gallery."""
from collections import defaultdict
import hashlib
from itertools import zip_longest
import json
import re

import redemption
import stamps
import timeline


def gallery(root, cards, data):
    claims = defaultdict(list)
    for profile in data["profiles"]:
        for row in profile["rows"]:
            claims[row["code_url"]].append(row)
    for row in data["unlinked"]:
        claims[row["code_url"]].append(row)

    groups = {name: {} for name in ("Stamps", "Messages", "Destinations", "Splashes", "Designs")}
    labels, designs = set(), defaultdict(set)
    by_port = {c["port"]: c for c in cards}
    for source in data["sources"]:
        card = by_port[source["port"]]
        index = json.loads(redemption.rider_index(root, card).read_text())
        if any(index[k] != source[k] for k in ("identity", "timeline")):
            raise ValueError("Outdated Rider directory")
        site = timeline.inside(root, card["search"]).parent.parent
        previews = redemption.previews(root, card)
        museum = stamps.museum(root, card)
        base = card["url"]
        for code, record in index["records"].items():
            match = re.fullmatch(r"((?:primary/|commercial/)?)pay-codes/(pay-code-[0-9]+)/", code)
            if not match:
                raise ValueError("Unexpected Pay Code path")
            prefix, ref = match.groups()
            label = {"": "Testing", "primary/": "Payout · Primary", "commercial/": "Payout · Commercial"}[prefix]
            labels.add(label)
            url = base + code
            stamp = museum.get(code, {})
            design = stamp.get("design") or record.get("design", "")
            version = str(stamp.get("version") or record.get("version") or "")
            edition = design + (" · v" + version if version else "")
            use = dict(label=label, code=ref, url=url, edition=edition, design=design,
                       claims=sorted(claims.get(url, []), key=lambda r: r["date"], reverse=True))

            def add(kind, key, title, **fields):
                item = groups[kind].setdefault(key, dict(kind=kind, title=title, uses=[], **fields))
                item["uses"].append(use)

            if design:
                designs[design].add(version)
                add("Designs", (design, version), edition, text="Recorded design configuration")
            if stamp:
                digest = stamp["stampImage"]
                path = base+"stamp-images/"+digest+"/"
                add("Stamps", digest, edition, image=path+"preview.png", full=path+"original.png",
                    text="Rendered "+stamp["rendered"][:10]+" · Manila")
            if record.get("message"):
                add("Messages", record["message"], record["message"])
            if record.get("splashes"):
                path = prefix+"assets/splashes/"+ref+"-preview.png"
                digest = hashlib.sha256(timeline.inside(site, path).read_bytes()).hexdigest()
                add("Splashes", digest, "Splash artwork", image=base+path, full=base+path)
            elif record.get("splashConfigured"):
                add("Splashes", url, "Splash configured", text="No image archived")
            if record.get("domain"):
                domain = record["domain"]
                preview = previews.get(code, {})
                if preview.get("domain") != domain:
                    add("Destinations", url, domain, text="No saved web preview")
                    continue
                digest = preview.get("image") or preview.get("icon")
                image = base+"rider-previews/"+digest+".png" if digest else ""
                key = (domain, preview["title"], preview.get("description"), digest, preview["date"])
                add("Destinations", key, preview["title"], image=image, full=image,
                    text=preview.get("description", ""), caption=domain+" · Captured "+preview["date"])

    for group in groups.values():
        for item in group.values():
            item["uses"].sort(key=lambda u: (u["label"], u["code"]))
    # Show one example of each edition before repeating a popular design.
    editions = defaultdict(list)
    for item in sorted(groups["Stamps"].values(), key=lambda item: (item["title"], item["text"])):
        editions[item["title"]].append(item)
    ordered = [[item for batch in zip_longest(*editions.values()) for item in batch if item]]
    ordered.extend(sorted(group.values(), key=lambda item: (-len(item["uses"]), item["title"]))
                   for name, group in groups.items() if name != "Stamps")
    items = [item for batch in zip_longest(*ordered) for item in batch if item]
    return dict(items=items, labels=sorted(labels), designs=sorted(designs),
                evolving=sorted(name for name, versions in designs.items() if len(versions) > 1),
                counts={name: len(group) for name, group in groups.items()})
