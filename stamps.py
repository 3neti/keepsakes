"""Join verified stamp supplements to frozen Pay Codes without changing either archive."""
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import json
import os
from pathlib import Path
import re

import timeline


def read(path):
    return json.loads(path.read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stamp_index(root, card):
    return timeline.index_path(root, card).with_suffix(".stamps.json")


def originals(folder):
    for part in sorted(folder.glob("part[0-9]*")):
        receipt = read(part/"export-receipt.json")
        verified = read(part/"verification.json")
        require(verified["status"] == "verified_outside_creation_service" and verified["complete"]
                and all(verified[k] == receipt[k] for k in ("archive_sha256", "manifest_sha256", "plan_hash")),
                "Unverified stamp export")
        extracted = part/"extracted"
        codes = read(extracted/"snapshot/pay-codes.json")["pay_codes"]
        references = {code["reference"]: code["code_fingerprint"] for code in codes}
        rows = read(extracted/"snapshot/stamp-artifacts.json")["records"]
        require(len(rows) == len(references) == receipt["artifact_count"], "Stamp count mismatch")
        for row in rows:
            ref = row["voucher"]
            require(re.fullmatch(r"pay-code-\d+", ref) and row["archive_path"] == f"snapshot/stamps/{ref}.png",
                    "Unexpected artwork path")
            file = timeline.inside(extracted, row["archive_path"])
            require(hashlib.sha256(file.read_bytes()).hexdigest() == row["sha256"], "Stamp checksum mismatch")
            yield references[ref], row["sha256"], file


def match(folders, available):
    refs = defaultdict(list)
    for source, snapshot in folders.items():
        codes = {row["reference"]: row["code_fingerprint"] for row in read(snapshot/"pay-codes.json")["pay_codes"]}
        for row in read(snapshot/"rider-content.json")["records"]:
            code = row["voucher"]
            if available[source]["availability"][code] == "verified":
                refs[row["stamp"]["sha256"]].append((codes[code], f"{source}/pay-codes/{code}/"))
    return refs


def render(folder, refs, artifacts):
    from PIL import Image
    previews = folder/"previews"
    previews.mkdir(mode=0o700, exist_ok=True)
    pixels, media, links, originals_by_code = {}, {}, {}, {}
    for fingerprint, digest, path in artifacts:
        require(digest in refs and any(fp == fingerprint for fp, _ in refs[digest]),
                "Stamp does not match the frozen Pay Code")
        with Image.open(path) as image:
            require(image.format == "PNG" and not image.is_animated and 34853 not in image.getexif(),
                    "Expected a static PNG without GPS")
            rgba = image.convert("RGBA")
            pixel_hash = hashlib.sha256(str(rgba.size).encode() + rgba.tobytes()).hexdigest()
            canonical = pixels.setdefault(pixel_hash, digest)
            if canonical not in media:
                rgba.thumbnail((420, 420), Image.Resampling.LANCZOS)
                rgba.info.clear()
                preview = previews/(canonical+".png")
                rgba.save(preview)
                media[canonical] = dict(original=path.relative_to(folder).as_posix(),
                                        preview=hashlib.sha256(preview.read_bytes()).hexdigest())
        for _, target in refs[digest]:
            links[target] = canonical
            originals_by_code[target] = digest
    require(len(links) == sum(map(len, refs.values())) and links, "Incomplete stamp coverage")
    return dict(links=links, media=media, originals_by_code=originals_by_code)


def load(root, card):
    if not card.get("herd_site") or (card.get("timeline") or {}).get("kind") != "paired":
        return None
    try:
        data = read(stamp_index(root, card))
        if data["identity"] == card["identity"] and data["timeline"] == card["timeline"]:
            return data
    except (KeyError, ValueError, OSError, TypeError):
        pass
    return None


def publish_museum(root, card, folders):
    supplement = load(root, card)
    require(supplement, "Missing stamp supplement")
    records = {}
    for source, snapshot in folders.items():
        for row in read(snapshot/"rider-content.json")["records"]:
            code = f"{source}/pay-codes/{row['voucher']}/"
            digest = supplement["links"].get(code)
            if not digest:
                continue
            require(code not in records and digest in supplement["media"], "Invalid stamp mapping")
            expected = supplement.get("originals_by_code", supplement["links"])[code]
            require(row["stamp"]["sha256"] == expected, "Mismatched stamp metadata")
            rendered = datetime.fromisoformat(row["stamp"]["rendered_at"])
            require(rendered.tzinfo is not None, "Missing render timezone")
            records[code] = dict(design=row["design_id"] or "Unspecified", version=row["design_version"],
                                 rendered=rendered.astimezone(ZoneInfo("Asia/Manila")).isoformat(),
                                 stampImage=digest)
    require(records and records.keys() == supplement["links"].keys(), "Incomplete museum coverage")
    timeline.write_index(stamp_index(root, card).with_suffix(".museum.json"),
                         dict(identity=card["identity"], timeline=card["timeline"], records=records))


def museum(root, card):
    supplement = load(root, card)
    if supplement:
        try:
            data = read(stamp_index(root, card).with_suffix(".museum.json"))
            records = data["records"]
            if (data["identity"] == card["identity"] and data["timeline"] == card["timeline"]
                    and {code: r["stampImage"] for code, r in records.items()} == supplement["links"]):
                return records
        except (KeyError, ValueError, OSError, TypeError, AttributeError):
            pass
    return {}


def image_bytes(root, card, path):
    match = re.fullmatch(r"stamp-images/([a-f0-9]{64})/(preview|original)\.png", path)
    if not match:
        return None
    digest, kind = match.groups()
    try:
        data = load(root, card)
        item = data["media"][digest]
        if not re.fullmatch(r"stamp-supplement-\d{8}", data["folder"]):
            return None
        base = timeline.inside(root, card["search"]).parents[3]
        folder = timeline.inside(base, data["folder"])
        name = item["original"] if kind == "original" else "previews/"+digest+".png"
        if kind == "original" and not re.fullmatch(r"part\d+/extracted/snapshot/stamps/pay-code-\d+\.png", name):
            return None
        body = timeline.inside(folder, name).read_bytes()
        if hashlib.sha256(body).hexdigest() == (digest if kind == "original" else item["preview"]):
            return body
    except (KeyError, ValueError, OSError, TypeError, IndexError):
        pass
    return None


if __name__ == "__main__":
    import argparse
    import tomllib
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("folder", type=Path)
    parser.add_argument("primary", type=Path)
    parser.add_argument("commercial", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    root = Path.home()/"InstanceKeepsakes"
    card, = [c for c in tomllib.loads((root/"library.toml").read_text())["collection"] if c["port"] == args.port]
    folder = args.folder.resolve()
    require(card["herd_site"] and card["timeline"]["kind"] == "paired"
            and folder.parent == timeline.inside(root, card["search"]).parents[3]
            and re.fullmatch(r"stamp-supplement-\d{8}", folder.name), "Unexpected stamp directory")
    available = read(folder.parent/f"stamp-availability-{folder.name[-8:]}.json")
    refs = match(dict(primary=args.primary, commercial=args.commercial), available)
    result = render(folder, refs, originals(folder))
    data = dict(identity=card["index"], timeline=card["timeline"], folder=folder.name, **result)
    timeline.write_index(folder/"index.json", data)
    timeline.write_index(stamp_index(root, card), data)
    publish_museum(root, card | dict(identity=card["index"]), dict(primary=args.primary, commercial=args.commercial))
    print(len(result["links"]), "Pay Code links,", len(refs), "distinct PNGs,", len(result["media"]), "distinct renderings")
