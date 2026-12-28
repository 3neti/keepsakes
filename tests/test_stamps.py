import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import stamps


class StampTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.card = dict(identity="collection", port=9000, timeline={"kind": "paired"}, herd_site=True,
                         search="archive/paired/site/search/search_index.json")
        self.folder = self.root/"archive/stamp-supplement-20261228"
        self.folder.mkdir(parents=True)
        self.index = stamps.stamp_index(self.root, self.card)
        self.index.parent.mkdir()

    def test_only_verified_bytes_of_the_current_herd_collection_are_returned(self):
        media = b"private image"
        digest = hashlib.sha256(media).hexdigest()
        file = self.folder/"part1/extracted/snapshot/stamps/pay-code-000001.png"
        file.parent.mkdir(parents=True)
        file.write_bytes(media)
        data = dict(identity="collection", timeline=self.card["timeline"], folder=self.folder.name,
                    media={digest: dict(original=file.relative_to(self.folder).as_posix())})
        self.index.write_text(json.dumps(data))
        path = f"stamp-images/{digest}/original.png"
        self.assertEqual(stamps.image_bytes(self.root, self.card, path), media)
        for change in [dict(herd_site=False), dict(identity="old"), dict(timeline={"kind": "claims"})]:
            self.assertIsNone(stamps.image_bytes(self.root, self.card | change, path))
        for invalid in [path.replace("original", "../original"), path.replace(digest, "0"*64)]:
            self.assertIsNone(stamps.image_bytes(self.root, self.card, invalid))
        file.write_bytes(b"changed")
        self.assertIsNone(stamps.image_bytes(self.root, self.card, path))

    def test_different_png_metadata_shares_a_preview_but_pixel_changes_survive(self):
        try:
            from PIL import Image, PngImagePlugin
        except ImportError:
            self.skipTest("Run with the docs-tooling Pillow environment")
        images = []
        refs = {}
        for i in range(3):
            file = self.folder/f"{i}.png"
            image = Image.new("RGB", (12, 8), "navy")
            if i == 2:
                image.putpixel((1, 1), (12, 12, 12))
            metadata = PngImagePlugin.PngInfo()
            metadata.add_text("comment", str(i))
            image.save(file, pnginfo=metadata)
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            images.append((str(i), digest, file))
            refs[digest] = [(str(i), str(i))]
        refs[images[0][1]].append(("other", "also"))
        result = stamps.render(self.folder, refs, images)
        self.assertEqual(len(result["media"]), 2)
        self.assertEqual(len(list((self.folder/"previews").glob("*.png"))), 2)
        links = result["links"]
        self.assertEqual(links["0"], links["1"])
        self.assertEqual(links["0"], links["also"])
        self.assertNotEqual(links["0"], links["2"])
        with self.assertRaises(ValueError):
            stamps.render(self.folder, refs, [("wrong", *images[0][1:])])
