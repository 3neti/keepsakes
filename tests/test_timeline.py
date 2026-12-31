import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import app
import timeline


class TimelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.enterContext(patch.object(app.settings, "data", self.root))
        catalog = self.root / "library.toml"
        catalog.write_text("""[[collection]]
title="Album"
description="Example"
port=9101
search="site/search/search_index.json"
index="example.json"
label="Photos"
timeline={kind="album", source="private-manifest.json"}
""")
        self.enterContext(patch.object(app, "CATALOG", catalog))
        self.card = app.read_catalog(catalog, counts=False)[0]
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app),
                                        base_url="http://127.0.0.1:8780")
        self.addAsyncCleanup(self.client.aclose)

    async def test_private_map_accepts_only_matching_timeline_links(self):
        route = "item/123456abcdef/"
        timeline.save(self.root, self.card, [dict(path=route, image="", date="", basis="Undated",
                                                  title="Photo", status="")])
        file = self.root / "timelines/9101.locations.json"
        self.assertIn("No mapped memories", (await self.client.get("/map")).text)
        data = dict(identity=self.card["identity"], source=self.card["timeline"], points={route: [12.34567, -45]})
        file.write_text(json.dumps(data))
        html = (await self.client.get("/map")).text
        self.assertIn('data-lat="12.346"', html)
        self.assertIn('/view/9101/' + route, html)
        self.assertNotIn('12.34567', html)
        self.assertNotIn('12.346', (await self.client.get("/timeline")).text)
        for change in [dict(identity="old"), dict(points={route: [91, 2]}),
                       dict(points={"https://outside.example/": [1, 2]}), dict(points={route: [True, 1]})]:
            file.write_text(json.dumps(data | change))
            self.assertIn("Location index unavailable", (await self.client.get("/map")).text)

    def test_related_records_match_profile_source_and_collection(self):
        self.card["timeline"] = dict(kind="paired", source="paired/events.json")
        def claim(prefix, number, profile="redeemer-01"):
            return dict(path=f"{prefix}/redemptions/claim-{number}/", image="", status="succeeded",
                        basis="Completed", date=f"2026-02-{number:02d}T01:00:00",
                        profile=f"{prefix}/redeemers/{profile}/")
        rows = [claim("primary", 1), claim("commercial", 1), claim("primary", 3),
                claim("primary", 2, "redeemer-02"), claim("primary", 6)]
        path = timeline.index_path(self.root, self.card)
        path.parent.mkdir()
        timeline.write_index(path, dict(identity=self.card["identity"], source=self.card["timeline"], events=rows))
        current = rows[2]["path"]
        detail = timeline.record_context(self.root, self.card, current+"index.html")
        self.assertEqual([r["path"] for r in detail["related"]], [rows[0]["path"], rows[4]["path"]])
        self.assertEqual(timeline.record_context(self.root, self.card, rows[1]["path"])["related"], [])
        archived = self.card | {"identity": "old"}
        self.assertEqual(timeline.record_context(self.root, archived, current)["related"], [])
        self.assertIsNone(timeline.record_context(self.root, self.card, "redemptions/"))

    def test_large_image_must_belong_to_the_same_thumbnail(self):
        row = dict(path="primary/redemptions/claim-1/", basis="Completed", date="2026-01-01T00:00:00",
                   image="primary/assets/pay-code-1/claim-1/selfie-preview.png",
                   large="primary/assets/pay-code-1/claim-1/selfie.jpg")
        timeline.validate(row)
        for invalid in ("https://example.org/x.png", row["large"].replace("primary", "commercial"),
                        row["large"].replace("selfie", "signature"), "../hidden.png"):
            with self.assertRaises(ValueError):
                timeline.validate(dict(row, large=invalid))

    def test_claim_dates_and_no_contact_export(self):
        source = dict(reference="claim-000001", attempted_at="2025-12-31T16:02:03Z",
                      status="execution_failed", mobile="private-number")
        attempt, complete = timeline.claims([source, dict(source, completed_at="2026-01-02T04:00:00+08:00")])
        self.assertEqual((attempt["date"], attempt["basis"]), ("2026-01-01T00:02:03", "Attempted"))
        self.assertEqual((complete["date"], complete["basis"]), ("2026-01-02T04:00:00", "Completed"))
        self.assertNotIn("private-number", json.dumps(attempt))
        self.assertEqual(attempt["status"], "execution_failed")
        with self.assertRaises(ValueError):
            list(timeline.claims([dict(source, attempted_at="2026-01-01T01:00:00")]))

    def test_voucher_uses_local_page_only(self):
        doc = """<article><table><thead><tr><th>Voucher</th><th>Redeemed</th></tr></thead>
        <tbody><tr><td><a href="../vouchers/v0001/">private-code</a></td>
        <td>31 Jan 2026 · 13:30</td></tr></tbody></table></article>"""
        row = next(timeline.vouchers(doc))
        self.assertEqual(row["date"], "2026-01-31T13:30:00")
        self.assertEqual(row["path"], "vouchers/v0001/")
        self.assertNotIn("private-code", json.dumps(row))

    async def test_photo_privacy_provenance_and_missing_index(self):
        rows = []
        for i, basis in enumerate(["Camera timestamp", "File modified · Manila", "Unknown"]):
            key = f"{i:012x}"
            rows.append(dict(id=key, cat="photos", day="Undated" if i == 2 else "2025-03-02",
                             basis=basis, time="12:00:00", file="original-secret.jpg"))
            for path in [f"item/{key}/index.html", f"thumbs/{key}.jpg"]:
                dest = self.root / "site" / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.touch()
        (self.root / "private-manifest.json").write_text(json.dumps(rows))
        self.assertIn("Timeline unavailable", (await self.client.get("/timeline")).text)
        records = timeline.build(self.root, self.card)
        self.assertEqual([r["basis"] for r in records], ["Camera", "File modified", "Undated"])
        self.assertEqual(records[-1]["date"], "")
        timeline.save(self.root, self.card, records)
        response = await self.client.get("/timeline")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertIn("/view/9101/item/000000000001/", response.text)
        self.assertNotIn("original-secret", response.text)
        self.assertNotIn("private-manifest", response.text)
        self.assertNotIn("Timeline unavailable", response.text)
        records[0]["image"] = "https://example.org/photo.jpg"
        timeline.save(self.root, self.card, records)
        self.assertIn("Timeline unavailable", (await self.client.get("/timeline")).text)

    def test_mismatched_index_or_traversal_is_rejected(self):
        timeline.save(self.root, self.card, [dict(date="", basis="Undated", title="Photograph",
                                               image="", path="item/000000000000/", status="")])
        self.card["identity"] = "changed.json"
        self.assertEqual(timeline.entries(self.root, [self.card]), ([], ["Album"]))
        with self.assertRaises(ValueError):
            timeline.inside(self.root, "../outside")

class PairedTests(unittest.IsolatedAsyncioTestCase):
    async def test_herd_only_routes_and_map(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            self.enterContext(patch.object(app.settings, "data", root))
            catalog = root / "library.toml"
            catalog.write_text("""[[collection]]
title="Paired"
label="Claims"
description="Example"
port=8775
herd_site=true
index="paths.json"
search="site/search/search_index.json"
timeline={kind="paired",source="events.json"}
""")
            self.enterContext(patch.object(app, "CATALOG", catalog))
            self.enterContext(patch.object(app.settings, "catalog", catalog))
            self.assertEqual(app.read_catalog(catalog), [])
            self.enterContext(patch.object(app.settings, "herd", True))
            card, = app.read_catalog(catalog, counts=False)
            site = root/"site"
            (site/"search").mkdir(parents=True)
            (site/"search/search_index.json").write_text("{}")
            (site/"index.html").write_text("<head></head>")
            (site/"private").symlink_to(catalog)
            points, records = {}, []
            for source in ("primary", "commercial"):
                route = source + "/redemptions/claim-000001/"
                (site/route).mkdir(parents=True)
                (site/route/"index.html").write_text("<article>" + source + "</article>")
                records.append(dict(source=source, reference="claim-000001", status="prepared",
                                    attempted_at="2026-01-01T00:00:00Z"))
                points[route] = [10.123, 20]
            def save():
                (root/"events.json").write_text(json.dumps(dict(records=records, points=points)))
                timeline.save(root, card, timeline.build(root, card))
            save()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app),
                                         base_url=app.settings.origin) as client:
                report = await client.get("/map")
                for route in points:
                    url = card["url"] + route
                    self.assertIn(url, report.text)
                    self.assertIn(route.split("/")[0], (await client.get(url)).text)
                self.assertEqual((await client.get(card["url"] + "private")).status_code, 404)
            points[route] = [10.123456, 20]
            with self.assertRaises(ValueError):
                save()
