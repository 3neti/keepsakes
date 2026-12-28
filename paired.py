"""Build an offline collection from two verified Instance Keepsake Viewer inventories."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image


def prefix(nav, source):
    if isinstance(nav, list):
        return [prefix(item, source) for item in nav]
    if isinstance(nav, dict):
        return {k: prefix(v, source) for k,v in nav.items()}
    return source+"/"+nav


def build(bundle, snapshots, viewer, instance, title):
    docs = bundle / "docs"
    docs.mkdir(parents=True)
    nav = [{"Overview": "index.md"}]
    events, paths, points = [], {}, {}
    precise = set()
    for source, snapshot in snapshots.items():
        folder = bundle.parent / ("work-" + source)
        folder.mkdir()
        viewer.generate(snapshot, folder/"viewer", instance, snapshot.extracted.parent.name)
        for claim in snapshot.claims.values():
            events.append(dict(source=source, **{key: claim.get(key) for key in
                               ("reference", "status", "attempted_at", "completed_at")}))
        for (code, ref), name in snapshot.sidecars.items():
            if snapshot.claims[ref]["voucher"] != code:
                raise ValueError("Location and claim disagree")
            gps = json.loads((snapshot.extracted/name).read_text())["location"]["value"]
            pair = [float(gps[key]) for key in ("latitude", "longitude")]
            if not all(-limit <= n <= limit for n, limit in zip(pair, (90, 180))):
                raise ValueError("Invalid location")
            precise.update(str(n) for n in pair if n != round(n, 3) and len(str(n).split(".")[-1]) >= 5)
            points[f"{source}/redemptions/{ref}/"] = [round(n, 3) for n in pair]
        for evidence in snapshot.evidence.values():
            for row in evidence:
                key = source + "/" + row["archive_path"]
                paths[key] = key
                with Image.open(snapshot.extracted / row["archive_path"]) as image:
                    if 34853 in image.getexif():
                        raise ValueError("GPS metadata in original image")
        cfg = json.loads((folder/"viewer/mkdocs.yml").read_text())
        nav.append({source.title(): prefix(cfg["nav"], source)})
        shutil.copytree(folder/"viewer/docs", docs/source)
        for page in (docs/source).rglob("*.md"):
            body = page.read_text()
            body = re.sub(r"^# ", "# "+source.title()+" · ", body, count=1, flags=re.M)
            if source == "commercial" and page.parent.name in {"pay-codes", "redemptions"}:
                claim = snapshot.claims.get(page.stem)
                ref = claim["voucher"] if claim else page.stem
                if ref in snapshot.pay_codes:
                    owner = {"1": "A", "2": "B"}[ref.split("-")[-1][0]]
                    body = body.replace("\n", f"\n\nCommercial group {owner} · archive-local label.\n", 1)
            page.write_text(body)
        directory = docs/source/"redeemers/index.md"
        clean, removed = re.subn(r'<div id="lookup">.*?</div>', "Mobile numbers are masked in this collection.",
                                 directory.read_text(), flags=re.S)
        if removed != 1:
            raise ValueError("Unexpected lookup form")
        directory.write_text(clean)
    for asset in cfg["extra_css"] + cfg["extra_javascript"]:
        first = docs/"primary"/asset
        if first.read_bytes() != (docs/"commercial"/asset).read_bytes():
            raise ValueError("Viewer assets disagree")
        (docs/asset).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(first, docs/asset)
    overview = [f"# {title}", f"{len(paths)} images · {len(events)} claims · {len(points)} mapped claims",
                "Claim and redeemer numbers are local to each source. Mobile numbers are masked."]
    for key, snapshot in snapshots.items():
        overview.extend([f"## [{key.title()}]({key}/index.md)",
                         f"{len(snapshot.pay_codes)} Pay Codes · {len(snapshot.claims)} claims",
                         f"[Pay Codes]({key}/pay-codes/index.md) · [Redemptions]({key}/redemptions/index.md) · "
                         f"[Redeemers]({key}/redeemers/index.md) · [Integrity]({key}/integrity.md)"])
    (docs/"index.md").write_text("\n\n".join(overview)+"\n")
    cfg.update(site_name=title, nav=nav)
    (bundle/"mkdocs.yml").write_text(json.dumps(cfg))
    subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict"], cwd=bundle, check=True)
    (bundle/"paths.json").write_text(json.dumps(paths))
    (bundle/"events.json").write_text(json.dumps(dict(records=events, points=points)))
    for snapshot in snapshots.values():
        viewer.check_contact_privacy(snapshot, bundle)
    for file in bundle.rglob("*"):
        if file.suffix in {".md", ".json", ".html", ".xml", ".js"} and file.is_file():
            body = file.read_text()
            if any(value in body for value in precise):
                raise ValueError("Precise coordinate detected")


def main(receipt, name):
    import viewer
    os.umask(0o077)
    root = receipt.resolve().parent
    report = json.loads(receipt.read_text())
    if (report["verified"] is not True or report["source"] != "x-PayOut/production"
            or not re.fullmatch(r"paired-[0-9-]+", name) or len(report["archives"]) != 2):
        raise ValueError("Invalid paired build request")
    snapshots = {}
    for source, record in zip(("primary", "commercial"), report["archives"]):
        ref = record["reference"]
        if not re.fullmatch(r"payout-[0-9-]+-" + source, ref):
            raise ValueError("Unexpected archive reference")
        snapshot = viewer.inventory(root/ref)
        if any(snapshot.receipt[k] != record[k] for k in ("archive_sha256", "manifest_sha256", "plan_hash")):
            raise ValueError("Verification record mismatch")
        snapshots[source] = snapshot
    if (root/name).exists():
        raise FileExistsError(name)
    with tempfile.TemporaryDirectory(dir=root) as staging:
        bundle = Path(staging)/name
        build(bundle, snapshots, viewer, "x-payout", "X-PayOut Production")
        (bundle/"build-receipt.json").write_text(json.dumps(dict(
            archives=report["archives"], files=viewer.site_inventory(bundle/"site")), indent=2))
        bundle.rename(root/name)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
