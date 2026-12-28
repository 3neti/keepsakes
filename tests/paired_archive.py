"""Synthetic only. Pass tagged Composer autoload.php and the standalone viewer directory."""
import base64
import hashlib
import http.server
import io
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from functools import partial
from PIL import Image

HERE = Path(__file__).resolve().parent
SCHEMA = "x-change.instance-keepsake."


def fixture(source):
    primary = source == "primary"
    codes, claims, evidence, riders, images, locations = [], [], [], [], {}, {}
    for i, number in enumerate([1] if primary else [100001, 200001], 1):
        code, claim = f"pay-code-{number:06}", f"claim-{i:06}"
        codes.append(dict(reference=code, account_reference="account-000001" if primary else None,
                          code_fingerprint=hashlib.sha256(code.encode()).hexdigest(), historical_only=True,
                          restorable=False, amount_minor=5000, currency="PHP", state="redeemed", created_at=None, expires_at=None, redeemed_at=None))
        claims.append(dict(voucher=code, reference=claim, claim_number=1, status="succeeded",
                           settlement_mode="provider_payout", claim_type="redeem", currency="PHP",
                           requested_amount_minor=1000, disbursed_amount_minor=1000, remaining_balance_minor=4000,
                           attempted_at=None, completed_at="2026-01-01T00:00:00Z", redeemer="redeemer-000001"))
        riders.append(dict(voucher=code, message=f"Synthetic {source}", message_format="plain", url=None,
                           redirect_url=None, splash=None, splash_format=None, splash_timeout=None, design_id=None,
                           design_version=None, stamp=None, stamp_settings=[], archive_path=None, splash_sha256=None))
        folder = f"snapshot/evidence/{code}/{claim}"
        for kind in (["selfie", "location"] if i == 1 else ["signature"]):
            buf = io.BytesIO()
            Image.new("RGB", (120, 80), (number % 251, 80, len(kind)*20)).save(buf, "PNG")
            data = buf.getvalue()
            path = f"{folder}/{kind}.png"
            images[path] = base64.b64encode(data).decode()
            evidence.append(dict(archive_path=path, requirement=kind, source="durable", mime_type="image/png",
                                 sha256=hashlib.sha256(data).hexdigest(), size=len(data), captured_at=None))
            if kind == "location":
                locations[folder+"/location.json"] = dict(schema=SCHEMA+"location.v1", sensitive=True,
                    location=dict(value=dict(latitude=1.23456789, longitude=2.34567891)))
    specs = {"pay-codes": dict(pay_codes=codes, issued_codes_are_historical_only=True),
             "claim-evidence": dict(records=evidence, omissions=[], blueprint_eligible=False),
             "redemptions": dict(records=claims), "rider-content": dict(records=riders, omissions=[])}
    if primary:
        specs["accounts"] = dict(accounts=[dict(account_reference="account-000001", profile=dict(redacted=True),
                                currency="PHP", client_funds_minor=0, outstanding_pay_codes_minor=0,
                                issuance_capacity_minor=0, observed_at="2026-01-01T00:00:00Z",
                                authority="observational_snapshot", restorable=False, reconciliation_required=True)])
    result = {k: dict(documents={f"snapshot/{k}.json": dict(schema=SCHEMA+k+".v1", **v)}) for k,v in specs.items()}
    result["claim-evidence"]["documents"].update(locations)
    result["claim-evidence"]["images"] = images
    result["redemptions"]["documents"]["snapshot/redeemer-contacts.json"] = dict(
        schema=SCHEMA+"redeemer-contacts.v1", records=[dict(reference="redeemer-000001", mobile="639000000001")])
    return result


def prefix(nav, source):
    if isinstance(nav, list):
        return [prefix(item, source) for item in nav]
    if isinstance(nav, dict):
        return {k: prefix(v, source) for k,v in nav.items()}
    return source+"/"+nav


def rehearse(root, autoload, viewer):
    def php(folder, *args, **kwargs):
        return subprocess.run(["php", str(HERE/"paired_archive.php"), autoload, *args], cwd=folder,
                              capture_output=True, text=True, **kwargs)
    def require(result):
        if result.returncode:
            raise RuntimeError(result.stderr or result.stdout)
        return result.stdout
    require(php(root, "key"))
    receipts, snapshots = {}, {}
    bundle = root/"combined"
    docs = bundle/"docs"
    docs.mkdir(parents=True)
    nav = [{"Synthetic rehearsal": "index.md"}]
    for source in ("primary","commercial"):
        folder = viewer.workspace(root, "synthetic", source, create=True)
        (folder/"archive").mkdir()
        receipt = json.loads(require(php(folder, "fixture", input=json.dumps(fixture(source)))))
        receipts[source] = receipt
        wrong = receipts["primary"]["archive_sha256"] if source == "commercial" else "0"*64
        bad = php(folder, "verify", wrong)
        assert bad.returncode and "checksum" in (bad.stderr+bad.stdout) and not (folder/"extracted").exists()
        bad = php(folder, "wrong-key", receipt["archive_sha256"])
        assert bad.returncode and "cannot be opened with this private key" in (bad.stderr+bad.stdout)
        assert not (folder/"extracted").exists() and not (folder/"verification.json").exists()
        require(php(folder, "verify", receipt["archive_sha256"]))
        snapshot = viewer.inventory(folder)
        assert snapshot.receipt["manifest_sha256"] == receipt["manifest_sha256"]
        assert snapshot.manifest["package_version"] == "v1.12.84"
        assert len(snapshot.sidecars) == 1
        snapshots[source] = snapshot
        viewer.generate(snapshot, folder/"viewer", "synthetic", source)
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
        print(source, snapshot.counts)
        directory = docs/source/"redeemers/index.md"
        clean, removed = re.subn(r'<div id="lookup">.*?</div>', "Exact lookup is disabled in this paired preview.",
                                 directory.read_text(), flags=re.S)
        assert removed == 1
        directory.write_text(clean)
    assert len(set.union(*(set(s.pay_codes) for s in snapshots.values()))) == 3
    assert all("claim-000001" in s.claims for s in snapshots.values())
    for asset in cfg["extra_css"] + cfg["extra_javascript"]:
        first = docs/"primary"/asset
        assert first.read_bytes() == (docs/"commercial"/asset).read_bytes()
        (docs/asset).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(first, docs/asset)
    (docs/"index.md").write_text("# Synthetic rehearsal\n\n" + "\n\n".join(
        f"## [{key.title()}]({key}/index.md)\n\n{len(s.claims)} claims · [Integrity]({key}/integrity.md)"
        for key,s in snapshots.items())+"\n")
    cfg.update(site_name="Synthetic paired keepsakes", nav=nav)
    (bundle/"mkdocs.yml").write_text(json.dumps(cfg))
    require(subprocess.run([sys.executable, "-m", "mkdocs", "build", "--strict"], cwd=bundle,
                           text=True, capture_output=True))
    for s in snapshots.values():
        viewer.check_contact_privacy(s, bundle)
    site = bundle/"site"
    for path in site.rglob("*"):
        if path.suffix in {".html",".json",".js",".xml"}:
            assert not any(v in path.read_bytes() for v in (b"1.23456789", b"2.34567891", b"639000000001"))
    search = json.loads((site/"search/search_index.json").read_text())["docs"]
    for source in snapshots:
        assert any(d["location"].startswith(source+"/redemptions/claim-000001/") for d in search)
    with http.server.ThreadingHTTPServer(("127.0.0.1",0),partial(http.server.SimpleHTTPRequestHandler,
                                                               directory=str(site))) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            subprocess.run(["node",str(HERE/"paired_archive.cjs"),f"http://127.0.0.1:{server.server_port}"],check=True)
        finally:
            server.shutdown()


if __name__ == "__main__":
    os.umask(0o077)
    sys.path.insert(0, str(Path(sys.argv[2]).resolve()))
    import viewer
    with tempfile.TemporaryDirectory(dir=Path.home()/"InstanceKeepsakes") as folder:
        rehearse(Path(folder).resolve(), str(Path(sys.argv[1]).resolve()), viewer)
