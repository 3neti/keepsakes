import json
from pathlib import Path
import tempfile
import unittest

import app
import redemption
import timeline


class RedemptionTests(unittest.TestCase):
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
