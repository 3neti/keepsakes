from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from cryptography.exceptions import InvalidTag

import photo_reader as reader
import photo_sync
import test_photo_batches as fixtures


class ReaderTests(unittest.TestCase):
    def setUp(self):
        f = fixtures.BatchTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.store = f.store
        self.root = f.root
        self.key = f.key
        self.original = f.original
        self.batch = self.store.commit("Hidden trip", [f.original])["batch"]
        self.item = self.store.catalog()[0]["rows"][0]["id"]
        self.archive = self.store.folder / (self.batch + ".kphoto")
        self.raw = self.archive.read_bytes()
        self.index = self.root / "photo-index" / (self.batch + ".kindex")
        self.cache = self.root / "photo-range-cache"
        self.client = Mock()
        self.client.get_object.return_value = {"Body": BytesIO(self.raw)}
        self.assertEqual(self.sync(), (1, 0))
        self.client.reset_mock()
        self.client.get_object.side_effect = self.remote
        self.spaces = self.enterContext(patch.object(reader, "spaces", return_value=self.client))

    def sync(self):
        return photo_sync.sync(self.root, self.key, self.client, reader.BUCKET)

    def remote(self, Bucket, Key, Range):
        self.assertEqual(Bucket, reader.BUCKET)
        self.assertEqual(Key, photo_sync.PREFIX + self.archive.name)
        a, b = map(int, Range.removeprefix("bytes=").split("-"))
        return dict(ResponseMetadata={"HTTPStatusCode": 206}, ContentLength=b-a+1,
                    ContentRange=f"bytes {a}-{b}/{len(self.raw)}", Body=BytesIO(self.raw[a:b+1]))

    def read(self, kind="preview"):
        return self.store.read(self.batch, self.item, kind)

    def test_catalog_thumbnail_and_recovery_without_archive(self):
        self.index.unlink()
        self.assertEqual(self.sync(), (0, 0))
        self.assertEqual(self.archive.read_bytes(), self.raw)
        self.archive.rename(self.root / "retained")
        for secret in (b"Hidden trip", b"private-thumbnail", self.original, self.item.encode()):
            self.assertNotIn(secret, self.index.read_bytes())
        self.assertEqual(self.store.catalog()[0]["label"], "Hidden trip")
        self.assertIsNone(self.store.commit("duplicate", [self.original])["batch"])
        self.assertEqual(self.read("thumb"), b"private-thumbnail")
        self.client.get_object.assert_not_called()
        self.assertEqual(self.read(), b"private-preview")
        self.assertEqual(self.read(), b"private-preview")
        self.client.get_object.assert_called_once()
        self.assertEqual(self.read("original"), self.original)
        self.assertEqual(self.spaces.call_args.args[0].name, "537-media-read")
        self.client.put_object.assert_not_called()
        for path in self.cache.iterdir():
            self.assertNotIn(b"private-preview", path.read_bytes())
            self.assertNotIn(self.original, path.read_bytes())
            self.assertFalse(path.stat().st_mode & 0o077)

    def test_verified_receipt_without_archive_requires_matching_authenticated_index(self):
        import json
        def receipt():
            return photo_sync.status(self.root, self.batch, identity=self.key)

        before = receipt()
        self.assertEqual(before["state"], "verified")
        self.archive.rename(self.root / "retained")
        self.assertEqual(receipt(), before)
        self.assertFalse(photo_sync.status(self.root, self.batch))
        path = self.root / "photo-sync" / (self.batch + ".json")
        for change in (dict(bucket="other"), dict(sha256="0"*64), dict(state="retry"),
                       dict(key="wrong"), dict(file=[0, 1])):
            path.write_text(json.dumps({**before, **change}))
            self.assertFalse(receipt())
        path.write_text(json.dumps(before))
        self.index.rename(self.root / "unavailable")
        self.assertFalse(receipt())

    def test_corrupt_cache_repair_and_eviction(self):
        with patch.object(reader, "LIMIT", len(self.original)+28):
            self.read()
            entry, = self.cache.iterdir()
            entry.write_bytes(bytes(entry.stat().st_size))
            self.assertEqual(self.read(), b"private-preview")
            self.assertEqual(self.client.get_object.call_count, 2)
            self.read("original")
            self.assertFalse(entry.exists())
            self.assertLessEqual(sum(p.stat().st_size for p in self.cache.iterdir()), reader.LIMIT)

    def test_malformed_or_tampered_ranges_fail_closed(self):
        for field, value in (("ContentRange", "wrong"), ("ContentLength", 0),
                             ("ResponseMetadata", {"HTTPStatusCode": 200}),
                             ("Body", BytesIO(b"x"*43))):
            self.client.get_object.side_effect = lambda **kw: {**self.remote(**kw), field: value}
            with self.assertRaises((ValueError, InvalidTag)):
                self.read()
            self.assertFalse(list(self.cache.iterdir()))

    def test_offline_fallback_and_lock_during_download(self):
        self.client.get_object.side_effect = TimeoutError()
        self.assertEqual(self.read(), b"private-preview")
        self.archive.rename(self.root / "retained")
        with self.assertRaises(ConnectionError):
            self.read()
        def lock(**kwargs):
            self.store.vault.keys = None
            return self.remote(**kwargs)
        self.client.get_object.side_effect = lock
        with self.assertRaises(PermissionError):
            self.read()
        self.assertFalse(list(self.cache.iterdir()))
