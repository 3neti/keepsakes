import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from jinja2 import Environment, FileSystemLoader

from photo_imports import enhance, filter_items, items


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(id=str(i)*12, sha=str(i)*64, cat="photos", day="2020-03-12",
                          basis=basis) for i, basis in enumerate(
            ["Camera timestamp", "File modified · Manila", "Undated"])]
        self.batches = [
            dict(label="Batch " + str(i), day=day,
                 members=[hashlib.sha256(self.rows[i]["sha"].encode()).hexdigest()])
            for i, day in enumerate(["2025-03-01", "2026-01-01", "2026-01-01"])]
        self.records = items(self.rows, self.batches)

    def test_latest_batch_and_inclusive_dates(self):
        self.assertEqual([r["batch"] for r in self.records], ["2", "1", "0"])
        self.assertEqual([r["new"] for r in self.records], [True, False, False])
        query = {"from": "2026-01-01", "to": "2026-01-01"}
        self.assertEqual(list(filter_items(self.records, query)), self.records[:2])
        self.assertEqual(list(filter_items(self.records, dict(query, batch="1", cat="photos"))),
                         self.records[1:2])

    def test_camera_dates_ignore_mtime_and_import(self):
        self.assertEqual(list(filter_items(self.records, {"date": "captured"})), self.records[2:])
        self.assertEqual(list(filter_items(self.records, {"date": "unknown"})), self.records[:2])
        with self.assertRaises(ValueError):
            list(filter_items(self.records, {"from": "2026-04-01", "to": "2025-04-01"}))

    def test_receipts_are_scoped_and_labels_escaped(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "recovery").mkdir()
            self.batches[2]["label"] = "<unsafe>"
            (root / "rows.json").write_text(json.dumps(self.rows))
            (root / "recovery/photo-imports.json").write_text(json.dumps(
                dict(source="rows.json", batches=self.batches)))
            env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"),
                              autoescape=True)
            page = b'<head></head><article class="content">original</article>'
            card = dict(timeline=dict(kind="album", source="rows.json"), url="/view/1234/")

            def render(**opts):
                return enhance(page, root, root, card, "photos/", opts, env)

            self.assertIn(b"Recently Added", render())
            result = render(recent="1", batch="2")
            self.assertIn(b"1 of 3 items", result)
            self.assertIn(b"&lt;unsafe&gt;", result)
            self.assertNotIn(b"<unsafe>", result)
            self.assertIn(b"No items match", render(recent="1", cat="videos"))
            card["timeline"]["source"] = "other.json"
            self.assertEqual(render(recent="1"), page)
