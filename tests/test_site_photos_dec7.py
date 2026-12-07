"""Dec 7, 2026 photos: White Miso PB listing, Brown Butter CC main, minis photos."""

from __future__ import annotations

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

IMAGES = ROOT / "static" / "images"

WMPB_ALT = (
    "White miso peanut butter cookie with a cracked top and "
    "flaky sea salt on a white plate, Scratch Cookie Cottage "
    "Austin"
)
WMPB_HOVER_ALT = (
    "Overhead view of a white miso peanut butter cookie with "
    "a cracked top and flaky sea salt on a white plate, "
    "Scratch Cookie Cottage Austin"
)
MINIS_PHOTOS = {
    "chocolate_chip": "images/minis/cc.jpg",
    "salted_caramel": "images/minis/salted_caramel.jpg",
    "peanut_butter": "images/minis/peanut_butter.jpg",
    "macadamia": "images/minis/macadamia.jpg",
}


def _minis_section(html: str) -> str:
    return html[html.index('id="minis-packs"'):html.index("Your info")]


def _img_tags(html: str) -> list[str]:
    return re.findall(r"<img\b[^>]*>", html, flags=re.S)


class SitePhotosDec7Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def test_minis_photos_flag_defaults_on(self):
        self.assertIs(Config.SHOW_MINIS_PHOTOS, True)

    def test_catalog_has_dedicated_minis_photo_per_flavor(self):
        catalog = Config.cookie_catalog()
        for cookie_id, path in MINIS_PHOTOS.items():
            with self.subTest(cookie=cookie_id):
                cookie = catalog[cookie_id]
                self.assertEqual(cookie["img_minis"], path)
                alt = cookie["img_minis_alt"]
                self.assertIn(cookie["name"].lower(), alt.lower())
                self.assertTrue(alt.endswith("Scratch Cookie Cottage Austin"))
                self.assertTrue((ROOT / "static" / path).is_file(), path)

    def test_new_images_are_web_sized_jpegs(self):
        paths = [IMAGES / "peanut_butter.jpg", IMAGES / "peanut_butter_alt.jpg"]
        paths += [ROOT / "static" / p for p in MINIS_PHOTOS.values()]
        for path in paths:
            with self.subTest(path=path.name):
                with Image.open(path) as im:
                    self.assertEqual(im.format, "JPEG")
                    self.assertEqual(im.mode, "RGB")
                    self.assertLessEqual(max(im.size), 1600)
                self.assertLessEqual(path.stat().st_size, 400_000)

    def test_homepage_uses_wmpb_alts(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertRegex(
            html,
            r'src="/static/images/peanut_butter\.jpg"\s+'
            r'alt="' + re.escape(WMPB_ALT) + r'"',
        )
        self.assertRegex(
            html,
            r'src="/static/images/peanut_butter_alt\.jpg"\s+'
            r'alt="' + re.escape(WMPB_HOVER_ALT) + r'"',
        )

    def test_order_minis_rows_use_dedicated_minis_photos_and_alts(self):
        self.assertTrue(Config.SHOW_MINIS_PHOTOS)
        html = self.client.get("/order").get_data(as_text=True)
        minis = _minis_section(html)
        catalog = Config.cookie_catalog()
        tags = [t for t in _img_tags(minis) if "qty-thumb" in t]
        self.assertEqual(len(tags), len(MINIS_PHOTOS))
        for cookie_id, path in MINIS_PHOTOS.items():
            with self.subTest(cookie=cookie_id):
                tag = next(t for t in tags if f"/static/{path}" in t)
                self.assertIn(
                    'alt="' + catalog[cookie_id]["img_minis_alt"] + '"', tag
                )
                self.assertNotIn("aria-hidden", tag)
        # The full-size catalog photos are not reused in the minis rows.
        for cookie_id in MINIS_PHOTOS:
            self.assertNotIn(f'/static/images/{cookie_id}.jpg"', minis)

    def test_order_full_size_rows_keep_catalog_photos(self):
        html = self.client.get("/order").get_data(as_text=True)
        before_minis = html[: html.index('id="minis-packs"')]
        self.assertIn("/static/images/peanut_butter.jpg", before_minis)
        self.assertIn("/static/images/chocolate_chip.jpg", before_minis)
        self.assertNotIn("/static/images/minis/", before_minis)

    def test_order_minis_rows_fall_back_to_catalog_image(self):
        catalog = {
            "future_flavor": {
                "name": "Future Flavor Crumble",
                "description": "No minis photo yet.",
                "img_default": "images/macadamia.jpg",
                "img_hover": "",
            }
        }
        with patch.object(Config, "cookie_catalog", return_value=catalog):
            html = self.client.get("/order").get_data(as_text=True)
        minis = _minis_section(html)
        tag = next(t for t in _img_tags(minis) if "qty-thumb" in t)
        self.assertIn("/static/images/macadamia.jpg", tag)
        self.assertIn('alt=""', tag)
        self.assertIn('aria-hidden="true"', tag)

    def test_order_minis_rows_hide_photos_when_flag_off(self):
        previous = Config.SHOW_MINIS_PHOTOS
        Config.SHOW_MINIS_PHOTOS = False
        try:
            html = self.client.get("/order").get_data(as_text=True)
        finally:
            Config.SHOW_MINIS_PHOTOS = previous
        self.assertNotIn("<img", _minis_section(html))


if __name__ == "__main__":
    unittest.main()
