import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import app
import redemption
import timeline


class RedemptionTests(unittest.TestCase):
    def test_private_previews_require_matching_collection_and_image_digest(self):
        directory = self.root/"timelines/rider-previews"
        directory.mkdir(parents=True, exist_ok=True)
        image = bytes.fromhex("89504e470d0a1a0a") + b"example"
        digest = hashlib.sha256(image).hexdigest()
        path = f"rider-previews/{digest}.png"
        file = directory/f"{digest}.png"
        file.write_bytes(image)
        index = dict(identity="example", timeline=self.card["timeline"], records={"code": {"image": digest}})
        (directory/"9000.json").write_text(json.dumps(index))
        self.assertEqual(redemption.preview_bytes(self.root, self.card, path), image)
        for change in [dict(identity="old"), dict(port=9001), dict(timeline={})]:
            self.assertIsNone(redemption.preview_bytes(self.root, self.card | change, path))
        self.assertIsNone(redemption.preview_bytes(self.root, self.card, "../" + path))
        file.write_bytes(image + b"tampered")
        self.assertIsNone(redemption.preview_bytes(self.root, self.card, path))

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.card = dict(identity="example", port=9000, title="Example", url="/view/9000/",
                         timeline=dict(kind="paired", source="events.json"),
                         presentation=app.presentation(dict(layout="journal"), {}),
                         search="site/search/search_index.json")
        self.folders = {}
        events = []
        for source in ("primary", "commercial"):
            folder = self.root / source
            folder.mkdir()
            self.folders[source] = folder
            (self.root/"site"/source).mkdir(parents=True)
            (self.root/"site"/source/"index.html").touch()
            for name, data in {
                "pay-codes": dict(pay_codes=[{}]),
                "redemptions": dict(records=[dict(status="succeeded", disbursed_amount_minor=123, currency="PHP"),
                                              dict(status="prepared", disbursed_amount_minor=999)]),
                "redeemer-contacts": dict(records=[dict(mobile="639000000001")]),
                "claim-evidence": dict(records=[dict(requirement="selfie")]),
            }.items():
                (folder/(name+".json")).write_text(json.dumps(data))
            for i in range(2):
                events.append(dict(title="Attempt", path=f"{source}/redemptions/claim-{i}/", status="",
                                   basis="Attempted", date="2026-10-10T12:00:00", image=""))
        (self.root/"events.json").write_text('{"points":{}}')
        timeline.save(self.root, self.card, events)

    def test_combines_counts_without_merging_routes_or_publishing_contacts(self):
        result = redemption.build(self.root, self.card, self.folders)
        self.assertNotIn("639000000001", json.dumps(result))
        totals = result["summaries"][""]
        self.assertEqual([totals[k] for k in ("claims", "succeeded", "minor", "selfie", "mobiles")],
                         [4, 2, 246, 2, 1])
        self.assertEqual(len({r["url"] for r in totals["recent"]}), 4)
        timeline.write_index(redemption.index(self.root, self.card), result)
        for source in self.folders:
            options = redemption.display(self.root, self.card, source + "/")["redemption"]
            self.assertEqual(options["summary"]["claims"], 2)
            self.assertTrue(all(source in row["url"] for row in options["summary"]["recent"]))
        detail = redemption.display(self.root, self.card, "commercial/redemptions/claim-1/")
        self.assertIsNone(detail["redemption"]["summary"])
        self.assertIn(b"redemption.js", app.decorate(b"<head></head>", detail))

    def test_single_source_and_stale_index_fallback(self):
        self.card["timeline"]["kind"] = "claims"
        timeline.save(self.root, self.card, [
            dict(path=f"redemptions/claim-{i}/", title="Example", basis="Undated", date="", image="", status="")
            for i in range(2)])
        (self.root/"site/index.html").touch()
        result = redemption.build(self.root, self.card, {"": self.folders["primary"]})
        timeline.write_index(redemption.index(self.root, self.card), result)
        self.assertFalse(redemption.display(self.root, self.card, "")["redemption"]["paired"])
        self.card["identity"] = "another archive"
        self.assertNotIn("redemption", redemption.display(self.root, self.card, ""))

    def test_refuses_mismatched_claim_counts(self):
        (self.folders["primary"]/"redemptions.json").write_text('{"records":[]}')
        with self.assertRaises(ValueError):
            redemption.build(self.root, self.card, self.folders)


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.site = self.root/"site"
        self.counts = {}
        for source, count in (("primary", 2), ("commercial", 1)):
            self.counts[source] = {"selfie": count}
            directory = self.site/source/"selfie"
            directory.mkdir(parents=True)
            (directory.parent/"index.html").write_text("<title>Example</title><article></article>")
            for number in range(1, count+1):
                page = directory if number == 1 else directory/"page-002"
                page.mkdir(exist_ok=True)
                asset = directory.parent/f"photo-{number}.jpg"
                asset.touch()
                link = "../" * number
                (page/"index.html").write_text(f"""
                    <article><p>Page {number} of {count}</p>
                    <ul><li><a href="{link}">claim-000001</a>
                    <img src="{link}{asset.name}"></li></ul></article>""")

    def test_repeated_references_and_later_pages_keep_their_source(self):
        import directories
        page = directories.directory(self.site, "selfie", self.counts)
        self.assertEqual([img["src"] for img in page.select("img")],
                         ["../primary/photo-1.jpg", "../primary/photo-2.jpg", "../commercial/photo-1.jpg"])
        self.assertEqual([a["href"] for a in page.select("article a")],
                         ["../primary/", "../primary/", "../commercial/"])

    def test_rejects_incomplete_pagination_and_external_targets(self):
        import directories
        file = self.site/"primary/selfie/page-002/index.html"
        original = file.read_text()
        for changed in (original.replace("of 2", "of 3"), original.replace("../../", "https://example.org/")):
            file.write_text(changed)
            with self.assertRaises(ValueError):
                directories.directory(self.site, "selfie", self.counts)

    def test_saved_directory_checks_identity_and_content_before_use(self):
        import hashlib
        import personal
        card = dict(port=9000, identity="fixture", timeline={"kind": "paired"}, herd_site=True,
                    search="site/search/search_index.json")
        manifest = redemption.directory_index(self.root, card)
        manifest.parent.mkdir()
        content = b"<article>Fixture</article>"
        digest = hashlib.sha256(content).hexdigest()
        manifest.write_text(json.dumps(dict(identity="fixture", timeline=card["timeline"], hashes={"selfie": digest})))
        file = manifest.with_name(digest+".html")
        file.write_bytes(content)
        self.assertEqual(personal.page_key(self.root, card, "selfie/index.html"), ("fixture", "selfie/"))
        self.assertEqual(redemption.combined_page(self.root, card, "selfie/"), content)
        for change in (dict(identity="other"), dict(herd_site=False)):
            self.assertIsNone(redemption.combined_page(self.root, card | change, "selfie/"))
        file.write_bytes(b"changed")
        self.assertIsNone(redemption.combined_page(self.root, card, "selfie/"))
        with self.assertRaises(personal.HTTPException):
            personal.page_key(self.root, card, "selfie/")


class RiderTests(unittest.TestCase):
    def test_only_published_text_and_offline_artwork_are_projected(self):
        from bs4 import BeautifulSoup
        article = BeautifulSoup("""
        <article><h2 id="rider-experience">Rider experience</h2>
        <p>Design · Amber · Version 3</p>
        <img class="evidence-preview" src="../../assets/splashes/pay-code-000001-preview.png">
        <p><strong>Splash content</strong></p><p>private HTML</p>
        <p><strong>Message</strong></p><p>Hello [mobile hidden]</p>
        <p><strong>Destination</strong></p><p>https://example.org/path?key=private</p>
        </article>""", "html.parser").article
        self.assertEqual(redemption.rider_record(article, "pay-code-000001"), dict(
            design="Amber", version="3", domain="example.org", message="Hello [mobile hidden]",
            splashConfigured=True, splashes=True))
        self.assertNotIn("splashes", redemption.rider_record(article, "pay-code-000002"))

    def test_shared_identifiers_are_scoped_to_the_linked_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            card = dict(port=9000, identity="test", timeline=dict(kind="paired"))
            path = redemption.rider_index(root, card)
            path.parent.mkdir()
            records = {f"{source}/pay-codes/pay-code-000001/": {"message": source}
                       for source in ["primary", "commercial"]}
            path.write_text(json.dumps(dict(identity="test", timeline=card["timeline"], records=records)))
            route = "primary/redeemers/redeemer-000001/"
            content = b'<a href="../../pay-codes/pay-code-000001/">Code</a>'
            self.assertEqual(redemption.page_riders(root, card, route, content),
                             {"primary/pay-codes/pay-code-000001/": {"message": "primary"}})
            self.assertEqual(redemption.page_riders(root, card, "primary/pay-codes/pay-code-000001/", b""),
                             {"primary/pay-codes/pay-code-000001/": {"message": "primary"}})
            self.assertFalse(redemption.page_riders(root, dict(card, identity="other"), route, content))
            self.assertFalse(redemption.page_riders(root, card, "primary/selfie/", content))


class PeriodTests(unittest.TestCase):
    def test_completed_manila_dates_exclude_failed_and_unrecorded_amounts(self):
        import periods
        row = dict(status="succeeded", currency="PHP", disbursed_amount_minor=1050,
                   completed_at="2026-10-31T16:00:00Z", redeemer="r1", settlement_mode="provider_payout")
        groups = periods.claims([
            dict(row, completed_at="2026-12-25T02:00:00+00:00", settlement_mode="account_funding"),
            dict(row, status="pending", completed_at=None),
            dict(row, status="execution_failed", completed_at="2026-01-01T10:00:00Z"),
            dict(row, disbursed_amount_minor=None, completed_at="2026-12-30T02:00:00Z"),
            row,
        ])
        for key in ("total", "r1"):
            self.assertEqual(periods.period(groups[key]), dict(minor=2100, text="from 1 Nov 2026 to 25 Dec 2026"))
        for key in ("2026-11", "provider_payout"):
            self.assertEqual(periods.period(groups[key]), dict(minor=1050, text="on 1 Nov 2026"))
        self.assertIsNone(periods.period([]))

    def test_repeated_redeemer_ids_have_independent_ranges(self):
        import periods
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sources = {}
            for source, day in (("primary", "01"), ("commercial", "13")):
                dest = root/source
                dest.mkdir()
                row = dict(status="succeeded", currency="PHP", disbursed_amount_minor=100,
                           completed_at=f"2026-11-{day}T01:00:00Z", redeemer="redeemer-000001")
                (dest/"redemptions.json").write_text(json.dumps(dict(records=[row])))
                sources[source] = dest
            pages = periods.archive_pages(sources)
            card = dict(port=9000, identity="fixture", timeline=dict(kind="paired"))
            periods.publish(root, card, pages)
            self.assertEqual(periods.lookup(root, card, "index.html")["total"]["text"],
                             "from 1 Nov 2026 to 13 Nov 2026")
            self.assertEqual(periods.lookup(root, card, "commercial/redeemers/redeemer-000001/")["total"]["text"],
                             "on 13 Nov 2026")
            self.assertIsNone(periods.lookup(root, dict(card, identity="other"), "summary/"))


class UnifiedTests(unittest.TestCase):
    def test_normalized_numbers_join_but_mask_collisions_and_missing_numbers_stay_separate(self):
        import redeemers
        with tempfile.TemporaryDirectory() as tmp:
            folders = []
            for i, number in enumerate(["09171234567", "+63 917 123 4567", "639179994567"]):
                folder = Path(tmp)/str(i)
                folders.append(folder)
                folder.mkdir()
                def write(name, data):
                    (folder/(name+".json")).write_text(json.dumps(data))
                write("redeemer-contacts", dict(records=[dict(reference="redeemer-1", mobile=number)]))
                write("pay-codes", dict(pay_codes=[dict(reference="pay-code-1", code_fingerprint=str(i))]))
                row = dict(reference="claim-1", voucher="pay-code-1", redeemer="redeemer-1", status="succeeded",
                           currency="PHP", completed_at="2026-08-01T20:00:00Z", disbursed_amount_minor=125)
                image = dict(archive_path="snapshot/evidence/pay-code-1/claim-3/selfie.jpg", requirement="selfie")
                write("claim-evidence", dict(records=[image] if i == 2 else []))
                write("redemptions", dict(records=[row, dict(row, reference="claim-2", redeemer=None),
                                                   dict(row, reference="claim-3", status="execution_failed")]))
            cards = [dict(port=i, identity=str(i), timeline={}, url=f"/view/{i}/") for i in [1, 2]]
            data = redeemers.build(*cards, folders)
            self.assertEqual((len(data["profiles"]), data["shared"], len(data["unlinked"])), (2, 1, 3))
            ledger = redeemers.ledger(data)
            self.assertEqual(ledger["totals"]["total"], "₱7.50")
            self.assertEqual(len(ledger["numbers"]), 2)
            self.assertEqual(len(ledger["rows"]), 9)
            with_images = [row for row in ledger["rows"] if row["evidence"]]
            self.assertEqual(len(with_images), 1)
            self.assertEqual(with_images[0]["url"], "/view/2/commercial/redemptions/claim-3/")
            self.assertEqual(redeemers.review_thumbnail(with_images[0]),
                             "/view/2/commercial/assets/pay-code-1/claim-3/selfie-preview.png")
            self.assertEqual(redeemers.review_thumbnail(dict(with_images[0], evidence=[])), "")
            self.assertEqual(redeemers.review_thumbnail(dict(with_images[0], voucher="../bad")), "")
            self.assertIsNone(with_images[0]["amount"])
            self.assertEqual(data["linked"]["total"], "₱3.75")
            self.assertEqual(data["linked"]["start"], "2026-08-02")
            self.assertNotIn("09171234567", json.dumps(data))
            with self.assertRaises(ValueError):
                redeemers.build(*cards, [folders[0], folders[0], folders[2]])


class RiderGalleryTests(unittest.TestCase):
    def test_shared_content_keeps_source_claims_and_versions_separate(self):
        import riders
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"timelines").mkdir()
            cards, claims = [], []
            for port, prefix in [(1, ""), (2, "primary/")]:
                card = dict(port=port, identity=str(port), timeline={}, url=f"/view/{port}/",
                            search=f"{port}/search/search_index.json")
                cards.append(card)
                code = prefix+"pay-codes/pay-code-1/"
                record = dict(message="<example>", design="example", version=str(port), splashes=True)
                index = dict(identity=str(port), timeline={}, records={code: record})
                redemption.rider_index(root, card).write_text(json.dumps(index))
                folder = root/str(port)/prefix/"assets/splashes"
                folder.mkdir(parents=True)
                (folder/"pay-code-1-preview.png").write_bytes(b"same artwork")
                claims.append(dict(code_url=card["url"]+code, date="2026-01-01", claim="claim-1",
                                   url=card["url"]+prefix+"redemptions/claim-1/", status="succeeded"))
            data = dict(sources=cards, profiles=[dict(rows=claims[:1])], unlinked=claims[1:])
            gallery = riders.gallery(root, cards, data)
            self.assertEqual(gallery["counts"], dict(Stamps=0, Messages=1, Designs=2, Destinations=0, Splashes=1))
            self.assertEqual(gallery["evolving"], ["example"])
            message = next(item for item in gallery["items"] if item["kind"] == "Messages")
            for use in message["uses"]:
                self.assertEqual([row["code_url"] for row in use["claims"]], [use["url"]])
            html = app.templates.get_template("riders.html").render(**gallery)
            self.assertIn("&lt;example&gt;", html)
