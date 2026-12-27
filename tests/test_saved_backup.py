import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from stories import StoryEdit, stories
from places import PlaceEdit, places, pin_id
import timeline
from people import PersonEdit, people
from albums import albums, AlbumEdit
from personal import Edit, personal
from saved_backup import backup, recover


class BackupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.key = self.root / "key"
        subprocess.run(["age-keygen", "-o", self.key], check=True, stderr=subprocess.DEVNULL)

    def test_round_trip_with_live_wal_and_older_snapshot(self):
        cards = [dict(identity="demo", port=8080, title="Demo", search="site/search/index.json")]
        (self.root / "site").mkdir()
        (self.root / "site/index.html").touch()
        item = personal(self.root, cards, Edit(action="save", port=8080, favorite=True,
                                              note="private memo", tags=["Trip", "日"]))
        with closing(sqlite3.connect(self.root / "personal.sqlite3")) as db:
            db.execute("PRAGMA journal_mode=WAL")
            first, count = backup(self.root, self.key)
            self.assertEqual(count, 1)
            db.execute("UPDATE saved SET note='new note'")
            db.commit()
            second, _ = backup(self.root, self.key)
        self.assertNotEqual(first, second)
        for archive, note in [(first, "private memo"), (second, "new note")]:
            folder = self.root / archive.stem
            restored, count = recover(archive, self.key, folder)
            self.assertEqual(restored.stat().st_mode & 0o777, 0o600)
            self.assertEqual(personal(folder, cards, Edit(action="list")), [dict(item, note=note)])
            with self.assertRaises(FileExistsError):
                recover(archive, self.key, folder)
        second.write_bytes(second.read_bytes()[:-20])
        with self.assertRaises(subprocess.CalledProcessError):
            recover(second, self.key, self.root / "broken")
        self.assertFalse((self.root / "broken").exists())

    def test_album_only_snapshot_restores_membership(self):
        cards = [dict(identity="demo", port=8080, title="Demo", search="site/search/index.json", url="/view/8080/")]
        (self.root / "site").mkdir()
        (self.root / "site/index.html").touch()
        album = albums(self.root, cards, AlbumEdit(action="create", name="Trip", port=8080))
        archive, count = backup(self.root, self.key)
        self.assertEqual(count, 0)
        folder = self.root / "recovered-albums"
        recover(archive, self.key, folder)
        restored = albums(self.root, cards, AlbumEdit(action="show", album=album["id"]), folder)
        self.assertEqual(restored["name"], "Trip")
        self.assertEqual(restored["items"][0]["url"], "/view/8080/")

    def test_story_restores_with_people_places_and_source(self):
        cards = [dict(identity="sample", port=8100, title="Photos", search="site/search/index.json", url="/view/8100/")]
        (self.root / "site").mkdir()
        (self.root / "site/index.html").touch()
        person = people(self.root, cards, PersonEdit(action="create", name="Alex"))
        place = places(self.root, cards, PlaceEdit(action="create", name="Park"))
        created = stories(self.root, cards, StoryEdit(action="create", name="A walk", port=8100,
                          people=[person["id"]], place=place["id"], text="A sunny day", day="2020-02-29"))
        archive, _ = backup(self.root, self.key)
        folder = self.root / "restored-stories"
        recover(archive, self.key, folder)
        result = stories(self.root, cards, StoryEdit(action="show", story=created["id"]), folder)
        entry = result["entries"][0]
        self.assertEqual(result["people"][entry["people"][0]], "Alex")
        self.assertEqual(result["places"][entry["place"]], "Park")
        self.assertEqual((entry["text"], entry["day"], entry["page"]["url"]),
                         ("A sunny day", "2020-02-29", "/view/8100/"))

    def test_places_restore_pin_and_manual_links(self):
        card = dict(identity="photos", port=8100, title="Photos", search="site/search/index.json",
                    url="/view/8100/", timeline=dict(kind="album", source="example.json"))
        (self.root / "site").mkdir()
        (self.root / "site/index.html").touch()
        path = "item/000000000001/"
        timeline.save(self.root, card, [dict(path=path, image="", title="Photo", date="", basis="Undated", status="")])
        (self.root / "timelines/8100.locations.json").write_text(
            '{"identity":"photos","source":{"kind":"album","source":"example.json"},"points":{"item/000000000001/":[1,2]}}')
        created = places(self.root, [card], PlaceEdit(action="create", name="Park", memories="Walks",
                                                     pin=pin_id((1, 2)), port=8100, title="Manual page"))
        archive, _ = backup(self.root, self.key)
        folder = self.root / "recovered-places"
        recover(archive, self.key, folder)
        result = places(self.root, [card], PlaceEdit(action="show", place=created["id"]), folder)
        self.assertEqual((result["name"], result["memories"]), ("Park", "Walks"))
        self.assertEqual(result["items"][0]["title"], "Manual page")
        self.assertEqual(result["photos"][0]["url"], "/view/8100/" + path)

    def test_people_and_link_context_restore(self):
        cards = [dict(identity="sample", port=8100, title="Photos", search="site/search/index.json", url="/view/8100/")]
        (self.root / "site").mkdir()
        (self.root / "site/index.html").touch()
        result = people(self.root, cards, PersonEdit(action="create", name="Alex", port=8100,
                                                     role="Pictured", note="At the park"))
        people(self.root, cards, PersonEdit(action="biography", person=result["id"], version=result["version"],
                                            birthday="2000-02-29", relationship="Friend", memories="A walk"))
        archive, _ = backup(self.root, self.key)
        folder = self.root / "recovered-people"
        recover(archive, self.key, folder)
        restored = people(self.root, cards, PersonEdit(action="show", person=result["id"]), folder)
        self.assertEqual(restored["name"], "Alex")
        self.assertEqual(restored["biography"], dict(birthday="2000-02-29", relationship="Friend",
                                                     memories="A walk", portrait=None))
        self.assertEqual(restored["links"][0]["note"], "At the park")
        self.assertEqual(restored["links"][0]["role"], "Pictured")

    def test_missing_database_does_not_create_one(self):
        with self.assertRaises(sqlite3.OperationalError):
            backup(self.root, self.key)
        self.assertFalse((self.root / "personal.sqlite3").exists())
