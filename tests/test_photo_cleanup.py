from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch

import photo_cleanup
import photo_sync
import test_photo_batches as fixtures


class CleanupTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.BatchTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.store = fixture.store
        self.root = fixture.root
        self.key = fixture.key
        self.state = self.root / "photo-sync"
        self.state.mkdir(mode=0o700)
        self.policy = self.state / photo_cleanup.POLICY
        self.policy.write_text((datetime.now(timezone.utc)-timedelta(days=1)).isoformat())
        self.policy.chmod(0o600)
        self.batch = self.store.commit("Private", [fixture.original, fixtures.picture(45)])["batch"]
        self.path = self.store.folder / (self.batch + ".kphoto")
        self.dest = self.root / photo_cleanup.QUARANTINE / self.path.name
        self.raw = self.path.read_bytes()
        self.writer = Mock()
        self.reader = Mock()
        for client in (self.reader, self.writer):
            client.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.raw)}
        self.spaces = self.enterContext(patch.object(photo_cleanup, "spaces", return_value=self.reader))
        self.fetch = self.enterContext(patch.object(photo_cleanup, "fetch",
            side_effect=lambda batch, start, length, size: self.raw[start:start+length]))

    def sync(self):
        return photo_sync.sync(self.root, self.key, self.writer, photo_sync.BUCKET)

    def test_verified_new_batch_moves_once_and_keeps_catalog_and_receipt(self):
        before = self.store.catalog()
        self.assertEqual(self.sync(), (1, 0))
        self.assertFalse(self.path.exists())
        self.assertEqual(self.dest.read_bytes(), self.raw)
        self.assertEqual(json.loads(self.dest.with_suffix(".json").read_text())["size"], len(self.raw))
        self.assertEqual(self.store.catalog(), before)
        self.assertEqual(photo_sync.status(self.root, self.batch, identity=self.key)["state"], "verified")
        self.assertEqual(self.sync(), (0, 0))
        self.writer.put_object.assert_called_once()
        self.reader.get_object.assert_called_once()
        self.reader.put_object.assert_not_called()
        self.assertEqual(self.spaces.call_args.args[0].name, "537-media-read")
        self.fetch.assert_called_once()

    def test_disabled_and_preexisting_imports_stay_active(self):
        self.policy.unlink()
        self.assertEqual(self.sync(), (1, 0))
        self.policy.write_text((datetime.now(timezone.utc)+timedelta(days=1)).isoformat())
        self.policy.chmod(0o600)
        self.assertEqual(self.sync(), (0, 0))
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.reader.get_object.assert_not_called()

    def test_independent_download_and_range_failures_retain_then_retry(self):
        self.reader.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.raw[:-1])}
        self.assertEqual(self.sync(), (1, 1))
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.reader.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.raw)}
        correct = self.fetch.side_effect
        self.fetch.side_effect = TimeoutError()
        self.assertEqual(self.sync(), (0, 1))
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.fetch.side_effect = correct
        self.assertEqual(self.sync(), (0, 0))
        self.assertEqual(self.dest.read_bytes(), self.raw)
        self.writer.put_object.assert_called_once()

    def test_conflicting_quarantine_never_overwritten(self):
        self.dest.parent.mkdir(mode=0o700)
        self.dest.write_bytes(b"keep")
        self.assertEqual(self.sync(), (1, 1))
        self.assertEqual(self.dest.read_bytes(), b"keep")
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_index_damage_or_failed_backup_never_moves_archive(self):
        self.writer.put_object.side_effect = TimeoutError()
        self.assertEqual(self.sync(), (0, 1))
        self.assertFalse(self.dest.exists())
        self.writer.put_object.side_effect = None
        self.reader.get_object.side_effect = TimeoutError()
        self.assertEqual(self.sync(), (1, 1))
        index, = (self.root / "photo-index").glob("*.kindex")
        index.write_bytes(b"invalid")
        self.reader.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.raw)}
        self.assertEqual(self.sync(), (0, 1))
        self.assertEqual(self.path.read_bytes(), self.raw)
