import json
from pathlib import Path
import struct
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import zlib

from cryptography.exceptions import InvalidTag

import photo_batches as batches
from photo_imports import items


def picture(color=80):
    def chunk(name, body):
        return (struct.pack(">I", len(body)) + name + body
                + struct.pack(">I", zlib.crc32(name + body)))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"tEXt", b"Comment\0private-test-metadata")
            + chunk(b"IDAT", zlib.compress((b"\0" + bytes([color] * 6)) * 2))
            + chunk(b"IEND", b""))


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.original = picture()
        self.frozen = picture(12)
        self.key = "AGE-SECRET-KEY-1" + "A" * 58
        self.viewer = SimpleNamespace(read=self.manifest)
        self.vault = SimpleNamespace(keys={batches.PHOTO_KEY: self.key}, viewer=self.viewer,
                                     session="owner", deadline=time.time() + 100)
        self.store = batches.PhotoBatches(self.root, self.vault, "owner")
        self.render = self.enterContext(patch.object(batches, "render", return_value=(
            "image/png", {"thumb": b"private-thumbnail", "preview": b"private-preview"})))

    def manifest(self, path):
        self.assertEqual(path, batches.MANIFEST)
        return json.dumps([{"sha": batches.digest(self.frozen)}]).encode()

    def test_additive_recovery_and_recently_added(self):
        first = self.store.commit("Private trip", [self.frozen, self.original, self.original])
        self.assertEqual((first["imported"], first["skipped"], first["backup"]), (1, 2, "pending"))
        self.render.assert_called_once()
        path, = self.store.folder.iterdir()
        blob = path.read_bytes()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
        for value in [self.original, self.key.encode(), b"private-test-metadata", b"private-preview",
                      b"private-thumbnail", b"Private trip", batches.digest(self.original).encode()]:
            self.assertNotIn(value, blob)
        index = batches.inspect_batch(path, self.key, first["batch"], verify=True)
        row, = index["rows"]
        self.assertEqual(self.store.read(path.stem, row["id"], "original"), self.original)
        self.assertEqual(self.store.read(path.stem, row["id"], "thumb"), b"private-thumbnail")
        self.assertEqual(self.store.read(path.stem, row["id"], "preview"), b"private-preview")
        self.assertIsNone(self.store.commit("Retry", [self.original])["batch"])
        self.store.commit("Next", [picture(95)])
        self.assertEqual(path.read_bytes(), blob)
        catalog = self.store.catalog()
        recent = items([r for b in catalog for r in b["rows"]], catalog)
        self.assertEqual([x["label"] for x in recent], ["Next", "Private trip"])
        self.assertTrue(recent[0]["new"])
        self.assertFalse(recent[1]["new"])

    def test_recovery_copy_needs_only_the_photo_identity(self):
        self.store.commit("Trip", [self.original])
        path, = self.store.folder.iterdir()
        copy = self.root / "download"
        copy.write_bytes(path.read_bytes())
        copy.chmod(0o600)
        self.vault.keys = None
        with self.assertRaises(PermissionError):
            self.store.read(path.stem, "x", "thumb")
        index = batches.inspect_batch(copy, "# restored copy\n" + self.key + "\n", path.stem, verify=True)
        self.assertEqual(index["rows"][0]["sha"], batches.digest(self.original))
        with self.assertRaises(ValueError):
            batches.inspect_batch(copy, "public identifier", path.stem)

    def test_request_bound_to_herd_owner(self):
        from builtin_auth import COOKIE
        login = SimpleNamespace(vault=self.vault, viewer_scope=SimpleNamespace(get=lambda: self.viewer),
                                session_hash=lambda x: x)
        settings = SimpleNamespace(herd=True, builtin=True, data=self.root, login=login)
        request = SimpleNamespace(state=SimpleNamespace(media_keys=self.vault.keys), cookies={COOKIE: "owner"})
        self.assertEqual(batches.PhotoBatches.for_request(settings, request).catalog(), [])
        request.cookies[COOKIE] = "other"
        with self.assertRaises(PermissionError):
            batches.PhotoBatches.for_request(settings, request)
        request.cookies[COOKIE] = "owner"
        request.state.media_keys = None
        with self.assertRaises(PermissionError):
            batches.PhotoBatches.for_request(settings, request)
        settings.herd = False
        with self.assertRaises(PermissionError):
            batches.PhotoBatches.for_request(settings, request)

    def test_wrong_key_relabel_and_tampering(self):
        self.store.commit("A", [self.original])
        path, = self.store.folder.iterdir()
        with self.assertRaises(InvalidTag):
            batches.inspect_batch(path, self.key.replace("A" * 58, "B" * 58), path.stem)
        with self.assertRaises(InvalidTag):
            batches.inspect_batch(path, self.key, "0"*32)
        with ZipFile(path) as z:
            objects = {n: z.read(n) for n in z.namelist()}
        with ZipFile(path, "w") as z:
            for n, data in objects.items():
                z.writestr(n, objects["0/thumb"] if n == "0/original" else data)
        with self.assertRaises(InvalidTag):
            batches.inspect_batch(path, self.key, path.stem, verify=True)

    def test_denied_session_expiry_and_reunlock(self):
        with self.assertRaises(PermissionError):
            batches.PhotoBatches(self.root, self.vault, "intruder")
        self.vault.deadline = 0
        with self.assertRaises(PermissionError):
            self.store.commit("A", [self.original])
        self.assertFalse(self.store.folder.exists())
        self.vault.deadline = time.time() + 100
        self.vault.viewer = SimpleNamespace(read=self.manifest)
        with self.assertRaises(PermissionError):
            self.store.catalog()

    def test_expiry_during_decode_rolls_back(self):
        def expire(data):
            self.vault.keys = None
            return self.render.return_value
        self.render.side_effect = expire
        with self.assertRaises(PermissionError):
            self.store.commit("A", [self.original])
        self.assertEqual(list(self.store.folder.iterdir()), [])

    def test_failed_selection_and_resource_limits_publish_nothing(self):
        def interrupted():
            yield self.original
            raise OSError("interrupted")

        with self.assertRaises(OSError):
            self.store.commit("A", interrupted())
        for limit in ("MAX_COUNT", "MAX_IMAGE", "MAX_BATCH"):
            with patch.object(batches, limit, 1), self.assertRaises(ValueError):
                self.store.commit("A", [self.original, picture(44)])
        for value in [b"", "../input.jpg", None]:
            with self.assertRaises(ValueError):
                self.store.commit("A", [value])
        self.assertEqual(list(self.store.folder.iterdir()), [])

    def test_unsafe_paths_and_busy_writer(self):
        with self.store._writer(), self.assertRaises(BlockingIOError):
            self.store.commit("A", [self.original])
        with self.assertRaises(ValueError):
            self.store.read("../../somewhere", "x", "original")
        self.store.folder.chmod(0o755)
        with self.assertRaises(PermissionError):
            self.store.commit("A", [self.original])
        self.store.folder.rmdir()
        self.store.folder.symlink_to(self.root)
        with self.assertRaises(PermissionError):
            self.store.commit("A", [self.original])
        with self.assertRaises(PermissionError):
            self.store.catalog()


@unittest.skipUnless(sys.platform == "darwin", "Apple ImageIO")
class NativePreviewTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("age-keygen"), "Requires age")
    def test_native_round_trip_with_generated_identity(self):
        key = subprocess.check_output(["age-keygen"], stderr=subprocess.DEVNULL).decode()
        viewer = SimpleNamespace(read=lambda _: b"[]")
        vault = SimpleNamespace(keys={batches.PHOTO_KEY: key}, viewer=viewer,
                                session="owner", deadline=time.time() + 60)
        with tempfile.TemporaryDirectory() as tmp:
            store = batches.PhotoBatches(Path(tmp).resolve(), vault, "owner")
            batch = store.commit("Native test", [picture()])["batch"]
            photo = store.catalog()[0]["rows"][0]
            self.assertEqual(store.read(batch, photo["id"], "original"), picture())
            self.assertNotIn(b"private-test-metadata", store.read(batch, photo["id"], "preview"))

    def test_native_decoder_strips_metadata_and_rejects_invalid_content(self):
        mime, images = batches.render(picture())
        self.assertEqual(mime, "image/png")
        for data in images.values():
            self.assertTrue(data.startswith(b"\xff\xd8"))
            self.assertNotIn(b"private-test-metadata", data)
        for invalid in [b"<svg></svg>", picture()[:40]]:
            with self.assertRaises(ValueError):
                batches.render(invalid)
