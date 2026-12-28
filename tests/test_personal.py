from datetime import date
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import app
import timeline


class PersonalTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.catalog = self.root / "library.toml"
        self.catalog.write_text("".join(f"""
[[collection]]
port={port}
index="{port}.json"
title="Shelf {port}"
description=""
label=""
search="site/search/search_index.json"
""" for port in (8101, 8102)))
        (self.root / "site").mkdir()
        (self.root / "site/index.html").write_text("original")
        self.enterContext(patch.object(app, "CATALOG", self.catalog))
        self.enterContext(patch.object(app.settings, "data", self.root))
        origin = "http://127.0.0.1:8780"
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app.app), base_url=origin, headers={"Origin": origin}))

    async def post(self, action="save", **values):
        return await self.client.post("/personal", json={"action": action, "port": 8101, **values})

    async def test_persist_and_clear(self):
        data = (await self.post(path="index.html", favorite=True, note="<test>",
                                tags=[" Trip ", "trip", "2025"])).json()
        self.assertEqual((await self.post("badges")).json(), [
            dict(port=8101, path="", favorite=True, annotated=True, noted=True, tagged=True)])
        self.assertEqual(data["tags"], ["Trip", "2025"])
        self.assertEqual((await self.post("read")).json(), data)
        self.assertEqual((await self.post("list")).json(), [data])
        self.assertFalse((await self.post("read", port=8102)).json()["favorite"])
        self.assertEqual((self.root / "personal.sqlite3").stat().st_mode & 0o777, 0o600)
        self.assertEqual((await self.post()).status_code, 409)
        self.assertEqual((await self.post(version=data["version"])).status_code, 200)
        self.assertEqual((await self.post("list")).json(), [])
        self.assertEqual((await self.post("badges")).json(), [])
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_batch_preserves_other_fields_and_skips_duplicates(self):
        pages = [dict(port=8101, path=""), dict(port=8102, path=""),
                 dict(port=8101, path="index.html")]
        saved = (await self.post(note="Keep me", title="Original", tags=["Trip"])).json()
        self.assertEqual((await self.post("favorite-many", pages=pages)).json(), {"changed": 2})
        self.assertEqual((await self.post("favorite-many", pages=pages)).json(), {"changed": 0})
        self.assertEqual((await self.post(version=saved["version"])).status_code, 409)
        result = await self.post("tag-many", pages=pages, tags=["trip", " Summer "])
        self.assertEqual(result.json(), {"changed": 2})
        row = (await self.post("read")).json()
        self.assertTrue(row["favorite"])
        self.assertEqual((row["note"], row["title"], row["tags"]), ("Keep me", "Original", ["Trip", "Summer"]))
        album = await self.album("create", name="Batch", pages=pages[:1])
        key = dict(album=album["id"], version=album["version"], pages=pages)
        result = await self.album("add-many", **key)
        self.assertEqual(result["changed"], 1)
        await self.album("add-many", expected=409, **key)
        key["version"] = result["version"]
        self.assertEqual((await self.album("add-many", **key))["changed"], 0)
        self.assertEqual((await self.album("list"))[0]["count"], 2)

    async def test_batch_rolls_back_on_overflow_or_unavailable_page(self):
        pages = [dict(port=8101, path=""), dict(port=8102, path="")]
        await self.post(port=8102, tags=[str(i) for i in range(20)])
        self.assertEqual((await self.post("tag-many", pages=pages, tags=["extra"])).status_code, 400)
        self.assertEqual((await self.post("read")).json()["tags"], [])
        pages[1]["path"] = "../bad/"
        self.assertEqual((await self.post("favorite-many", pages=pages)).status_code, 404)
        self.assertFalse((await self.post("read")).json()["favorite"])
        await self.album("create", name="Invalid", pages=pages, expected=404)
        self.assertEqual(await self.album("list"), [])

    async def test_invalid_inputs(self):
        for path in ("../index.html", "/index.html", "missing/", "a.png"):
            self.assertEqual((await self.post(path=path)).status_code, 404)
        self.assertEqual((await self.post(port=9000)).status_code, 404)
        self.assertEqual((await self.post(tags=["x" * 41])).status_code, 400)
        self.assertEqual((await self.post(note="a" * 5001)).status_code, 400)
        self.client.headers["Origin"] = "https://example.org"
        self.assertEqual((await self.post("list")).status_code, 403)

    async def test_reassigned_port(self):
        await self.post(note="memo")
        self.catalog.write_text(self.catalog.read_text().replace("port=8101", "port=8103"))
        self.assertEqual((await self.post("read", port=8103)).json()["note"], "memo")
        self.assertIn("Saved pages", (await self.client.get("/saved")).text)

    async def album(self, action, expected=200, **values):
        response = await self.client.post("/albums", json=dict(action=action, **values))
        self.assertEqual(response.status_code, expected, response.text)
        return response.json() if expected == 200 else None

    async def test_cross_archive_albums(self):
        saved = (await self.post(note="Keep this", favorite=True)).json()
        first = await self.album("create", name=" First ", port=8101, title="One")
        second = await self.album("create", name="Other", port=8101)
        await self.album("create", expected=409, name="fIrSt")
        album = first["id"]
        key = dict(album=album, version=first["version"])
        new = await self.album("add", **key, port=8102, title="Two")
        await self.album("delete", expected=409, **key)
        double = await self.album("add", album=album, version=new["version"], port=8101, path="index.html")
        self.assertCountEqual((await self.post("badges")).json(), [
            dict(port=8101, path="", favorite=True, annotated=True, noted=True, tagged=False, album=True),
            dict(port=8102, path="", album=True)])
        entries = await self.album("list", port=8101)
        self.assertEqual([(i["count"], i["included"]) for i in entries], [(2, 1), (1, 1)])
        result = await self.album("show", album=album)
        self.assertEqual([i["title"] for i in result["items"]], ["One", "Two"])
        member = result["items"][1]["id"]
        moved = await self.album("earlier", album=album, version=double["version"], member=member)
        self.assertEqual((await self.album("show", album=album))["items"][0]["title"], "Two")
        renamed = await self.album("rename", album=album, version=moved["version"], name="Trip")
        removed = await self.album("remove", album=album, version=renamed["version"], member=member)
        self.assertEqual(len((await self.album("show", album=album))["items"]), 1)
        await self.album("delete", album=album, version=removed["version"])
        await self.album("show", expected=404, album=album)
        self.assertEqual((await self.album("list"))[0]["id"], second["id"])
        self.assertEqual((await self.post("read")).json(), saved)
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_album_boundaries_and_reassigned_port(self):
        for path in ("../index.html", "https://example.org", "absent/"):
            await self.album("create", expected=404, name="Unsafe", port=8101, path=path)
        await self.album("create", expected=400, name="   ")
        result = await self.album("create", name="Trip", port=8101)
        self.catalog.write_text(self.catalog.read_text().replace("port=8101", "port=8103"))
        shown = await self.album("show", album=result["id"])
        self.assertEqual(shown["items"][0]["url"], "/view/8103/")
        self.catalog.write_text("collection=[]")
        shown = await self.album("show", album=result["id"])
        self.assertEqual(shown["items"][0]["url"], "")
        self.client.headers["Origin"] = "https://example.org"
        await self.album("delete", expected=403, album=result["id"], version=result["version"])

    async def test_album_move_preserves_intervening_order_and_checks_version(self):
        pages = []
        for i in range(4):
            (self.root / f"site/{i}").mkdir()
            (self.root / f"site/{i}/index.html").touch()
            pages.append(dict(port=8101, path=f"{i}/", title=str(i)))
        album = await self.album("create", name="Reorder", pages=pages)
        key = dict(album=album["id"], version=album["version"])
        members = (await self.album("show", album=album["id"]))["items"]
        await self.album("move", expected=404, member=members[0]["id"], target="missing", **key)
        await self.album("set-cover", expected=400, member=members[0]["id"], **key)
        await self.album("move", member=members[0]["id"], target=members[3]["id"], **key)
        await self.album("move", expected=409, member=members[1]["id"], target=members[0]["id"], **key)
        shown = await self.album("show", album=album["id"])
        self.assertEqual([item["title"] for item in shown["items"]], ["1", "2", "3", "0"])

    async def test_album_cover_follows_first_preview_and_order(self):
        self.catalog.write_text(self.catalog.read_text().replace('label=""',
            'label=""\ntimeline={kind="album",source="sample.json"}'))
        for i, card in enumerate(app.read_catalog(self.catalog), 1):
            ref = f"{i:012x}"
            page = self.root / "site" / "item" / ref
            page.mkdir(parents=True)
            (page / "index.html").touch()
            timeline.save(self.root, card, [dict(date="", basis="Undated", title="Photo",
                path=f"item/{ref}/", image=f"thumbs/{ref}.jpg", status="")])
        result = await self.album("create", name="Trip", port=8101, path="item/000000000001/")
        key = result["id"]
        result = await self.album("add", album=key, version=result["version"],
                                  port=8102, path="item/000000000002/")
        self.assertEqual((await self.album("list"))[0]["thumb"], "/view/8101/thumbs/000000000001.jpg")
        second = (await self.album("show", album=key))["items"][1]
        await self.album("earlier", album=key, member=second["id"], version=result["version"])
        self.assertEqual((await self.album("list"))[0]["thumb"], second["thumb"])
        shown = await self.album("show", album=key)
        selected = shown["items"][1]
        result = await self.album("set-cover", album=key, member=selected["id"], version=shown["version"])
        self.assertEqual((await self.album("list"))[0]["thumb"], selected["thumb"])
        await self.album("auto-cover", album=key, version=result["version"])
        self.assertEqual((await self.album("list"))[0]["thumb"], second["thumb"])
        album = await self.album("show", album=key)
        first = album["items"][1]
        batch = dict(album=key, version=album["version"], cover_index=0,
                     pages=[dict(port=8101, path="item/000000000001/")])
        for invalid in [second["thumb"], "https://invalid.example/image.png", "/view/8101/../bad"]:
            await self.album("add-many", expected=400, cover_thumb=invalid, **batch)
        pin = await self.album("add-many", cover_thumb=first["thumb"], **batch)
        self.assertEqual(pin["changed"], 0)
        self.assertEqual((await self.album("list"))[0]["thumb"], first["thumb"])
        moved = await self.album("earlier", album=key, member=first["id"], version=pin["version"])
        moved = await self.album("later", album=key, member=first["id"], version=moved["version"])
        self.assertEqual((await self.album("list"))[0]["thumb"], first["thumb"])
        await self.album("remove", album=key, member=first["id"], version=moved["version"])
        self.assertEqual((await self.album("list"))[0]["thumb"], second["thumb"])

    async def person(self, action, expected=200, **values):
        response = await self.client.post("/people", json=dict(action=action, **values))
        self.assertEqual(response.status_code, expected, response.text)
        return response.json() if expected == 200 else None

    async def test_dashboard_private_counts_and_calendar_wrap(self):
        await self.person("create", name="Private profile")
        await self.album("create", name="Private album")
        with patch.object(app, "viewer_online", return_value=True), patch.object(app, "datetime") as clock:
            clock.now.return_value.date.return_value = date(2026, 12, 31)
            events = [{"date": day} for day in ("2024-05-01", "", "2025-01-02")]
            with patch.object(timeline, "entries", return_value=(events, [])):
                html = (await self.client.get("/")).text
            self.assertIn("Explore January 2", html)
            self.assertIn("1 profile", html)
            self.assertIn("1 album", html)
            self.assertNotIn("Private profile", html)
            self.assertNotIn("Private album", html)
            self.assertIn("Write a story", html)
            with patch.object(app.sqlite3, "connect", side_effect=app.sqlite3.OperationalError):
                html = (await self.client.get("/")).text
                self.assertIn("Open people", html)
                self.assertIn("Birthdays are temporarily unavailable", html)

    async def test_home_anniversaries(self):
        with patch.object(app, "viewer_online", return_value=True), patch.object(app, "datetime") as clock:
            clock.now.return_value.date.return_value = date(2025, 2, 28)
            empty = await self.client.get("/")
            self.assertIn("No memories from previous years", empty.text)
            self.assertFalse((self.root / "personal.sqlite3").exists())
            profile = await self.person("create", name="Alex <test>")
            await self.person("biography", person=profile["id"], version=profile["version"],
                              birthday="2000-02-29", memories="Private recollections")
            self.assertNotIn("Alex", (await self.client.get("/")).text)
            clock.now.return_value.date.return_value = date(2028, 2, 29)
            events = [dict(date=stamp, title=f"Memory {i}", basis="Camera", collection="Photos",
                           url=f"/view/8101/item/{i}/", thumb="", status="")
                      for i, stamp in enumerate(["2024-02-29", "2020-02-29", "2016-02-29", "2012-02-29",
                                                 "2028-02-29", "2032-02-29", "2024-02-28", ""])]
            with patch.object(timeline, "entries", return_value=(events, ["Missing"])):
                html = (await self.client.get("/")).text
            self.assertIn("Alex &lt;test&gt;", html)
            self.assertIn("/people#" + profile["id"], html)
            self.assertNotIn("Private recollections", html)
            self.assertNotIn("2000-02-29", html)
            self.assertIn("More from February 29 (1)", html)
            self.assertIn("Timeline unavailable for Missing", html)
            for i in range(8):
                self.assertEqual(f"Memory {i}" in html, i < 4)

    async def test_calendar_groups_all_years_and_birthdays(self):
        profile = await self.person("create", name="Casey")
        await self.person("biography", person=profile["id"], version=profile["version"],
                          birthday="1996-02-29", memories="Private thoughts")
        events = [dict(date=stamp, title=f"Entry {i}", basis="Camera", collection="Photos",
                       url=f"/view/8101/item/{i}/", thumb="", status="")
                  for i, stamp in enumerate(["2024-02-29", "2024-02-29", "2020-02-29", "2020-02-28", ""])]
        with patch.object(timeline, "entries", return_value=(events, [])):
            html = (await self.client.get("/calendar?month=2&day=29")).text
            self.assertIn("February 29, 3 memories, birthday", html)
            self.assertIn("Feb<small>4</small>", html)
            self.assertIn("/people#" + profile["id"], html)
            self.assertNotIn("Private thoughts", html)
            self.assertNotIn("1996", html)
            self.assertEqual(html.count("<h3>2024</h3>"), 1)
            self.assertLess(html.index("Entry 1"), html.index("Entry 2"))
            self.assertNotIn("Entry 3", html)
            self.assertNotIn("Entry 4", html)
            empty = await self.client.get("/calendar?month=4")
            self.assertIn("No dated memories", empty.text)
            self.assertNotIn("Casey", empty.text)
        for query in ("month=0", "month=13", "month=2&day=30", "month=4&day=31", "day=0"):
            self.assertEqual((await self.client.get("/calendar?" + query)).status_code, 400)

    async def test_story_order_edits_and_unavailable_references(self):
        async def change(action, expected=200, **values):
            response = await self.client.post("/stories", json=dict(action=action, **values))
            self.assertEqual(response.status_code, expected, response.text)
            return response.json()
        person = await self.person("create", name="Alex")
        await change("create", 404, name="Invalid", port=8101, path="../outside")
        self.assertEqual(await change("list"), [])
        story = await change("create", name="Summer", port=8101, people=[person["id"]])
        key = dict(story=story["id"], version=story["version"])
        await change("add", 400, **key, text="Invalid", day="2023-02-29")
        await change("add", 409, **key, text="Invalid", place="unknown")
        first = await change("add", **key, day="2024-01-02", text="Later")
        await change("delete", 409, **key)
        second = await change("add", story=story["id"], version=first["version"], day="2024-01-01", text="Earlier")
        await self.person("delete", person=person["id"], version=person["version"])
        self.catalog.write_text(self.catalog.read_text().replace("8101.json","changed.json"))
        result = await change("show", story=story["id"])
        self.assertEqual([item["text"] for item in result["entries"]], ["Earlier", "Later", ""])
        self.assertFalse(result["people"])
        self.assertEqual(result["entries"][-1]["page"]["url"], "")
        other = await change("create", name="Other")
        await change("remove", 404, story=other["id"], version=other["version"], entry=result["entries"][0]["id"])
        await change("delete", story=story["id"], version=second["version"])
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_places_manual_links_and_conflicts(self):
        async def change(action, expected=200, **values):
            response = await self.client.post("/places", json=dict(action=action, **values))
            self.assertEqual(response.status_code, expected, response.text)
            return response.json()
        await change("create", 404, pin="unknown", name="Park")
        await change("create", 404, port=8101, path="../outside", name="Park")
        place = await change("create", name="Park", port=8101, memories="First visit")
        await change("create", 409, name=" park ")
        key = dict(place=place["id"], version=place["version"])
        edited = await change("add", **key, port=8102)
        await change("delete", 409, **key)
        profile = await change("show", place=place["id"])
        self.assertEqual(len(profile["items"]), 2)
        self.assertFalse(profile["photos"])
        self.assertEqual(profile["memories"], "First visit")
        self.assertNotIn("memories", (await change("list"))[0])
        other = await change("create", name="Home")
        await change("remove", 404, place=other["id"], version=other["version"], member=profile["items"][0]["id"])
        await change("delete", place=place["id"], version=edited["version"])
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_manual_people_cross_archive_links(self):
        saved = (await self.post(note="Unchanged", favorite=True)).json()
        album = await self.album("create", name="Trip", port=8101)
        first = await self.person("create", name=" Alex ", detail="School", port=8101,
                                  role="Pictured", note="On the left")
        second = await self.person("create", name="Alex", detail="Work", port=8101, role="Signer")
        await self.person("create", name="alex", detail=" school ", expected=409)
        profiles = await self.person("list", port=8101)
        self.assertEqual([person["linked"] for person in profiles], ["Pictured", "Signer"])
        key = dict(person=first["id"], version=first["version"])
        await self.person("link", port=8101, path="index.html", expected=409, **key)
        result = await self.person("link", port=8102, role="Redeemer", title="A claim", **key)
        await self.person("delete", expected=409, **key)
        profile = await self.person("show", person=first["id"])
        self.assertEqual([l["url"] for l in profile["links"]], ["/view/8102/", "/view/8101/"])
        self.assertEqual(profile["links"][1]["note"], "On the left")
        link = profile["links"][0]["id"]
        await self.person("portrait", person=second["id"], version=second["version"], link=link, expected=404)
        for birthday in ("2023-02-29", "9999-01-01", "20000101"):
            await self.person("biography", person=second["id"], version=second["version"],
                              birthday=birthday, expected=400)
        await self.person("unlink", person=second["id"], version=second["version"], link=link, expected=404)
        result = await self.person("change", person=first["id"], link=link, version=result["version"],
                                   role="Issuer", note="Correction")
        profile = await self.person("show", person=first["id"])
        self.assertEqual(profile["links"][0]["role"], "Issuer")
        result = await self.person("unlink", person=first["id"], link=link, version=result["version"])
        result = await self.person("edit", person=first["id"], version=result["version"], name="Renamed")
        await self.person("delete", person=first["id"], version=result["version"])
        await self.person("show", person=first["id"], expected=404)
        self.assertEqual((await self.person("list"))[0]["count"], 1)
        self.assertEqual((await self.album("show", album=album["id"]))["items"][0]["url"], "/view/8101/")
        self.assertEqual((await self.post("read")).json(), saved)
        self.assertEqual((self.root / "site/index.html").read_text(), "original")

    async def test_person_validation_and_missing_source(self):
        await self.person("create", name=" ", expected=400)
        await self.person("create", name="Person", role="Invalid", expected=400)
        for path in ("../index.html", "/outside", "https://example.org", "missing/"):
            await self.person("create", name="Person", path=path, port=8101, expected=404)
        created = await self.person("create", name="Person", port=8101)
        self.catalog.write_text(self.catalog.read_text().replace("port=8101", "port=8103"))
        profile = await self.person("show", person=created["id"])
        self.assertEqual(profile["links"][0]["url"], "/view/8103/")
        self.catalog.write_text("collection=[]")
        profile = await self.person("show", person=created["id"])
        self.assertEqual(profile["links"][0]["url"], "")
        self.client.headers["Origin"] = "https://example.org"
        await self.person("list", expected=403)
