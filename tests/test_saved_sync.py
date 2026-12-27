import io
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

from saved_sync import sync


class SyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.key = self.root / "key"
        subprocess.run(["age-keygen", "-o", self.key], check=True, stderr=subprocess.DEVNULL)
        self.db = self.enterContext(closing(sqlite3.connect(self.root / "personal.sqlite3")))
        self.db.execute("CREATE TABLE saved(collection,path,title,favorite,note,tags,version)")
        self.client = Mock()
        self.client.get_object.side_effect = lambda **kw: {
            "Body": io.BytesIO(self.client.put_object.call_args.kwargs["Body"])}
        self.run_sync = lambda: sync(self.root, self.key, self.client, "example")

    def test_private_change_only(self):
        self.assertEqual(self.run_sync(), "verified")
        self.assertEqual(self.run_sync(), "unchanged")
        self.client.put_object.assert_called_once()
        self.db.execute("INSERT INTO saved(note) VALUES ('synthetic private note')")
        self.db.commit()
        self.assertEqual(self.run_sync(), "verified")
        args = self.client.put_object.call_args.kwargs
        self.assertEqual(args["ACL"], "private")
        self.assertEqual(args["IfNoneMatch"], "*")
        self.assertNotIn(b"synthetic private note", args["Body"])
        self.assertTrue(args["Key"].startswith("saved/"))

    def test_bad_download_retries_same_object(self):
        download = self.client.get_object.side_effect
        self.client.get_object.side_effect = lambda **kw: {"Body": io.BytesIO(b"bad")}
        with self.assertRaises(ValueError):
            self.run_sync()
        self.assertFalse((self.root / "recovery/saved-sync.json").exists())
        first = self.client.put_object.call_args
        self.client.get_object.side_effect = download
        collision = Exception()
        collision.response = {"ResponseMetadata": {"HTTPStatusCode": 412}}
        self.client.put_object.side_effect = collision
        self.assertEqual(self.run_sync(), "verified")
        self.assertEqual(first, self.client.put_object.call_args)
