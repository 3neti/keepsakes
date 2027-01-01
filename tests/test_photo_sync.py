from io import BytesIO
import unittest
from unittest.mock import Mock, patch

import photo_sync
import test_photo_batches as fixtures


class PhotoSyncTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.BatchTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.root = fixture.root
        self.identity = fixture.key
        self.batch = fixture.store.commit("Hidden label", [fixture.original])["batch"]
        self.path = self.root / "photo-increments" / (self.batch + ".kphoto")
        self.client = Mock()
        self.client.put_object.side_effect = self.upload
        self.client.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.remote)}

    def upload(self, **kw):
        self.assertEqual(kw["ACL"], "private")
        self.assertEqual(kw["IfNoneMatch"], "*")
        self.assertEqual(kw["Key"], photo_sync.PREFIX + self.path.name)
        self.remote = kw["Body"].read()

    def run_sync(self):
        return photo_sync.sync(self.root, self.identity, self.client, "test")

    def status(self):
        return photo_sync.status(self.root, self.batch)

    def test_verified_download_and_skip_unchanged(self):
        with patch.object(photo_sync, "inspect_batch", wraps=photo_sync.inspect_batch) as inspect:
            self.assertEqual(self.run_sync(), (1, 0))
            self.assertEqual(inspect.call_count, 2)
            self.assertNotEqual(inspect.call_args.args[0], self.path)
            self.assertTrue(inspect.call_args.kwargs["verify"])
        self.assertNotIn(b"Hidden label", self.remote)
        self.assertNotIn(b"private-test-metadata", self.remote)
        self.assertEqual(self.status()["state"], "verified")
        self.assertEqual(self.run_sync(), (0, 0))
        self.client.put_object.assert_called_once()
        self.path.write_bytes(b"changed")
        self.assertFalse(self.status())
        self.assertEqual(self.run_sync(), (0, 1))
        self.client.put_object.assert_called_once()

    def test_retry_existing_object_only_after_matching_download(self):
        self.client.get_object.side_effect = TimeoutError()
        self.assertEqual(self.run_sync(), (0, 1))
        self.assertEqual(self.status()["state"], "retry")
        conflict = Exception()
        conflict.response = {"ResponseMetadata": {"HTTPStatusCode": 412}}
        self.client.put_object.side_effect = conflict
        for bad in [self.remote[:-1], self.remote + b"x", bytes(len(self.remote))]:
            self.client.get_object.side_effect = lambda **kw: {"Body": BytesIO(bad)}
            self.assertEqual(self.run_sync(), (0, 1))
            self.assertNotIn("verified", self.status())
        self.client.get_object.side_effect = lambda **kw: {"Body": BytesIO(self.remote)}
        self.assertEqual(self.run_sync(), (1, 0))
        self.assertTrue(self.status()["verified"])

    def test_wrong_identity_stops_before_upload(self):
        self.identity = self.identity[:-1] + "B"
        self.assertEqual(self.run_sync(), (0, 1))
        self.client.put_object.assert_not_called()
