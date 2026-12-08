"""PB cleanup: no peanut-topped PB photos, and the PB card is one static image."""

from __future__ import annotations

import hashlib
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402

IMAGES = ROOT / "static" / "images"
# pb-single-web.jpg: single WMPB cookie with a cracked top and flaky salt only.
NEW_PB_MD5 = "502484ae075e753da06287dab7dc82d5"
# Dec 8, 2026: the PB product photo (static/images/peanut_butter.jpg) was
# replaced with a tighter, brightened crop of the same salt-only PB photo.
# The blog PB heroes above keep the Dec 7 photo.
PB_PRODUCT_MD5 = "16df3cecda86991876f8cee74c98e68e"
# Replaced in place (same paths) with the new salt-only PB photo.
REPLACED_BLOG_IMAGES = [
    IMAGES / "blog" / "white-miso-peanut-butter-cookie-austin.jpg",
    IMAGES / "blog" / "fresh-cookie-delivery-austin.jpg",
    IMAGES / "blog" / "holiday-gifts-white-miso-peanut-butter-cookie.jpg",
]
NEW_PB_ALT = (
    "White miso peanut butter cookie with a cracked top and flaky sea salt "
    "on a white plate, Scratch Cookie Cottage Austin"
)
BLOG_SLUGS = [
    "what-does-miso-do-in-cookies",
    "sweet-and-salty-cookies",
    "cookie-gift-box-austin",
    "corporate-cookies-austin",
    "small-batch-cookies-austin",
    "soft-center-cookies-texture-guide",
    "holiday-cookie-gifts-austin",
    "fresh-cookie-delivery-austin",
]


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def _pb_card(html: str) -> str:
    """Homepage card for White Miso Peanut Butter (photo block only)."""
    start = html.index('src="/static/images/peanut_butter.jpg"')
    block_start = html.rindex('<div class="cookie-photo', 0, start)
    block_end = html.index('<div class="cookie-body">', start)
    return html[block_start:block_end]


class PbNoPeanutsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def test_pb_listing_has_no_hover_image(self):
        pb = Config.cookie_catalog()["peanut_butter"]
        self.assertEqual(pb["img_default"], "images/peanut_butter.jpg")
        self.assertFalse(pb.get("img_hover"))
        self.assertNotIn("img_hover_alt", pb)
        self.assertEqual(_md5(IMAGES / "peanut_butter.jpg"), PB_PRODUCT_MD5)

    def test_homepage_pb_card_is_single_static_image(self):
        html = self.client.get("/").get_data(as_text=True)
        card = _pb_card(html)
        self.assertNotIn("has-alt", card)
        self.assertNotIn("img-hover", card)
        self.assertEqual(len(re.findall(r"<img\b", card)), 1)
        self.assertIn('class="img-default"', card)

    def test_homepage_other_flavors_keep_hover_layer(self):
        # Dec 8, 2026: the salted caramel hover was dropped too (same as PB).
        html = self.client.get("/").get_data(as_text=True)
        for alt in ("chocolate_chip_alt.jpg", "macadamia_alt.jpg"):
            with self.subTest(alt=alt):
                self.assertIn(f"/static/images/{alt}", html)
        self.assertEqual(html.count("cookie-photo has-alt"), 2)

    def test_hover_layer_skipped_when_hover_equals_main(self):
        catalog = {
            "peanut_butter": {
                "name": "White Miso Peanut Butter",
                "description": "",
                "img_default": "images/peanut_butter.jpg",
                "img_hover": "images/peanut_butter.jpg",
            }
        }
        with patch("app.store_catalog", return_value=catalog):
            html = self.client.get("/").get_data(as_text=True)
        card = _pb_card(html)
        self.assertNotIn("has-alt", card)
        self.assertNotIn("img-hover", card)
        self.assertEqual(len(re.findall(r"<img\b", card)), 1)

    def test_removed_pb_hover_file_is_gone_and_unreferenced(self):
        self.assertFalse((IMAGES / "peanut_butter_alt.jpg").exists())
        for folder in ("templates", "content"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file() and path.suffix in {".html", ".md", ".css", ".js"}:
                    self.assertNotIn("peanut_butter_alt", path.read_text(encoding="utf-8"), path)
        for name in ("config.py", "app.py", "db.py", "blog.py", "seo_overrides.py"):
            self.assertNotIn("peanut_butter_alt", (ROOT / name).read_text(encoding="utf-8"), name)

    def test_replaced_blog_images_are_the_new_pb_photo(self):
        for path in REPLACED_BLOG_IMAGES:
            with self.subTest(path=path.name):
                self.assertTrue(path.is_file(), path)
                self.assertEqual(_md5(path), NEW_PB_MD5)

    def test_blog_pages_no_longer_describe_peanuts_on_pb(self):
        for slug in BLOG_SLUGS:
            with self.subTest(slug=slug):
                resp = self.client.get(f"/blog/{slug}")
                self.assertEqual(resp.status_code, 200)
                html = resp.get_data(as_text=True)
                alts = re.findall(r'<img\b[^>]*\balt="([^"]*)"', html, flags=re.S)
                for alt in alts:
                    self.assertNotRegex(alt.lower(), r"chopped peanuts|peanut topping")
        html = self.client.get("/blog").get_data(as_text=True)
        for alt in re.findall(r'<img\b[^>]*\balt="([^"]*)"', html, flags=re.S):
            self.assertNotRegex(alt.lower(), r"chopped peanuts|peanut topping")


if __name__ == "__main__":
    unittest.main()
