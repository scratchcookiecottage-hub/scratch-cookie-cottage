"""Brown Butter Chocolate Chip product photos and alt text."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402

MAIN_PATH = ROOT / "static" / "images" / "chocolate_chip.jpg"
HOVER_PATH = ROOT / "static" / "images" / "chocolate_chip_alt.jpg"
# Dec 7, 2026: main and hover swapped. Main is the overhead plate shot;
# hover is the angled plate shot that used to be the main image.
MAIN_ALT = (
    "Overhead view of a brown butter chocolate chip cookie "
    "with dark chocolate pools and flaky sea salt on a white "
    "plate, Scratch Cookie Cottage Austin"
)
HOVER_ALT = (
    "Brown butter chocolate chip cookie with dark chocolate "
    "pools and flaky sea salt on a white plate, Scratch Cookie "
    "Cottage Austin"
)
MAIN_MD5 = "40796738096744461431232a4ffed788"  # cc-single-overhead-web.jpg
HOVER_MD5 = "4b0895ccd1a2984f351ce3fceb9d4fb9"  # previous main (angled)


class BrownButterPhotosTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def test_web_images_are_jpegs_within_web_limits(self):
        # Main: Dec 7 overhead plate shot, portrait 3:4, used as supplied.
        # Hover: the angled plate shot, square 1200x1200.
        expected = {
            MAIN_PATH: ((1205, 1600), 400_000, MAIN_MD5),
            HOVER_PATH: ((1200, 1200), 280_000, HOVER_MD5),
        }
        for path, (size, max_bytes, md5) in expected.items():
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), path)
                with Image.open(path) as im:
                    self.assertEqual(im.format, "JPEG")
                    self.assertEqual(im.size, size)
                    self.assertEqual(im.mode, "RGB")
                self.assertLessEqual(path.stat().st_size, max_bytes)
                digest = hashlib.md5(path.read_bytes()).hexdigest()
                self.assertEqual(digest, md5)

    def test_main_and_hover_are_different_images(self):
        main = hashlib.md5(MAIN_PATH.read_bytes()).hexdigest()
        hover = hashlib.md5(HOVER_PATH.read_bytes()).hexdigest()
        self.assertNotEqual(main, hover)

    def test_home_renders_both_photos_and_descriptive_alts(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("/static/images/chocolate_chip.jpg", html)
        self.assertIn("/static/images/chocolate_chip_alt.jpg", html)
        self.assertRegex(
            html,
            r'src="/static/images/chocolate_chip\.jpg"\s+'
            r'alt="' + re.escape(MAIN_ALT) + r'"\s+width="400"\s+height="210"',
        )
        self.assertRegex(
            html,
            r'src="/static/images/chocolate_chip_alt\.jpg"\s+'
            r'alt="' + re.escape(HOVER_ALT) + r'"\s+width="400"\s+height="210"',
        )
        # Other flavors keep the generic fallback alts.
        self.assertIn("Macadamia White Chocolate cookie, close-up", html)
        self.assertIn(
            "Macadamia White Chocolate cookie on a simple background", html
        )

    def test_order_uses_main_photo_as_thumbnail(self):
        resp = self.client.get("/order")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("/static/images/chocolate_chip.jpg", html)
        # Order thumbs are decorative; the flavor name is the accessible label.
        pack = html[html.index("pack_chocolate_chip") - 400 : html.index("pack_chocolate_chip") + 200]
        self.assertIn('class="qty-thumb"', pack)
        self.assertIn('alt=""', pack)
        self.assertIn('width="48"', pack)
        self.assertIn('height="48"', pack)
        # Hover/overhead is a homepage card only, not a second order thumb.
        order_thumbs = html[html.index("qty-row") : html.index("Your info")]
        self.assertNotIn("chocolate_chip_alt.jpg", order_thumbs)

    def test_og_and_jsonld_use_the_main_product_photo(self):
        html = self.client.get("/").get_data(as_text=True)
        og = re.search(r'<meta property="og:image" content="([^"]+)"', html)
        self.assertIsNotNone(og)
        self.assertTrue(og.group(1).endswith("/static/images/chocolate_chip.jpg"))
        twitter = re.search(r'<meta name="twitter:image" content="([^"]+)"', html)
        self.assertIsNotNone(twitter)
        self.assertTrue(twitter.group(1).endswith("/static/images/chocolate_chip.jpg"))

        blocks = [
            json.loads(m)
            for m in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>',
                html,
                flags=re.S,
            )
        ]
        graph = next(b for b in blocks if "@graph" in b)["@graph"]
        chip = next(p for p in graph if p.get("name") == "Brown Butter Chocolate Chip")
        self.assertTrue(chip["image"].endswith("/static/images/chocolate_chip.jpg"))

    def test_story_fallback_uses_descriptive_alt(self):
        with patch.object(Config, "STORY_IMAGES", []):
            html = self.client.get("/story").get_data(as_text=True)
        self.assertIn("/static/images/chocolate_chip.jpg", html)
        self.assertIn(MAIN_ALT, html)
