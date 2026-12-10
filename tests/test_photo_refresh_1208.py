"""Dec 8, 2026 photo refresh: tighter/brighter PB product photo, new salted
caramel photo everywhere the regular SC photo appears, SC hover removed."""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
import seo_overrides  # noqa: E402

IMAGES = ROOT / "static" / "images"
PB_MD5 = "16df3cecda86991876f8cee74c98e68e"  # pb-cropped-bright-web.jpg, 1205x1600
SC_MD5 = "260e2cb563012a6a92e4a74d4b8e10f2"  # sc-portrait-web.jpg, 1200x1200
SC_HERO_MD5 = "d8220a9ef9fe872a3e6d53a2ced8f1e9"  # landscape crop of sc-portrait-balanced.jpg
# Kept as they were (origin/main a3c57ad).
UNCHANGED = {
    IMAGES / "blog" / "salted-caramel-pecan-cookie-dough-before-baking.jpg": "c8f20f61f275bf67f2d805bc93859b92",
    IMAGES / "blog" / "how-to-keep-cookies-fresh-austin.jpg": "525c70b4b2d8ba5ffb507a2d6e28bb11",
    IMAGES / "minis" / "salted_caramel.jpg": "7019321b14199f64d22d519ebae4e06d",  # Dec 9 minis re-crop like CC (was 91acbc09)
}
SC_ALT = (
    "Overhead view of a salted caramel chocolate pecan cookie with pecan "
    "halves, pools of caramel, dark chocolate chunks, and flaky sea salt on "
    "a white background, Scratch Cookie Cottage Austin"
)
SC_HERO_ALT = (
    "Close-up of a baked Salted Caramel Chocolate Pecan cookie topped with "
    "pecan halves, pools of caramel, dark chocolate chunks, and flaky sea salt"
)


def _md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def _card(html: str, src: str) -> str:
    start = html.index(f'src="{src}"')
    block_start = html.rindex('<div class="cookie-photo', 0, start)
    block_end = html.index('<div class="cookie-body">', start)
    return html[block_start:block_end]


class PhotoRefresh1208Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def test_image_files(self):
        expected = {
            IMAGES / "peanut_butter.jpg": (PB_MD5, (1205, 1600)),
            IMAGES / "salted_caramel.jpg": (SC_MD5, (1200, 1200)),
            IMAGES / "blog" / "salted-caramel-chocolate-pecan-cookies-austin.jpg": (
                SC_HERO_MD5,
                (1600, 1067),
            ),
        }
        for path, (md5, size) in expected.items():
            with self.subTest(path=path.name):
                self.assertEqual(_md5(path), md5)
                with Image.open(path) as im:
                    self.assertEqual(im.format, "JPEG")
                    self.assertEqual(im.size, size)
                    self.assertTrue(im.info.get("progressive"))
        for path, md5 in UNCHANGED.items():
            with self.subTest(path=path.name):
                self.assertEqual(_md5(path), md5)

    def test_salted_caramel_hover_removed(self):
        sc = Config.cookie_catalog()["salted_caramel"]
        self.assertEqual(sc["img_default"], "images/salted_caramel.jpg")
        self.assertFalse(sc.get("img_hover"))
        self.assertNotIn("img_hover_alt", sc)
        self.assertFalse((IMAGES / "salted_caramel_alt.jpg").exists())
        for folder in ("templates", "content"):
            for path in (ROOT / folder).rglob("*"):
                if path.is_file() and path.suffix in {".html", ".md", ".css", ".js"}:
                    self.assertNotIn("salted_caramel_alt", path.read_text(encoding="utf-8"), path)
        for name in ("config.py", "app.py", "db.py", "blog.py", "seo_overrides.py"):
            self.assertNotIn("salted_caramel_alt", (ROOT / name).read_text(encoding="utf-8"), name)

    def test_homepage_sc_card_is_single_static_image_with_alt(self):
        html = self.client.get("/").get_data(as_text=True)
        card = _card(html, "/static/images/salted_caramel.jpg")
        self.assertNotIn("has-alt", card)
        self.assertNotIn("img-hover", card)
        self.assertEqual(len(re.findall(r"<img\b", card)), 1)
        self.assertIn(SC_ALT, card)
        self.assertNotIn("salted_caramel_alt", html)

    def test_order_and_story_use_new_sc_photo(self):
        order = self.client.get("/order").get_data(as_text=True)
        self.assertEqual(order.count('src="/static/images/salted_caramel.jpg"'), 2)
        self.assertNotIn("salted_caramel_alt", order)
        story = self.client.get("/story").get_data(as_text=True)
        self.assertIn('src="/static/images/salted_caramel.jpg"', story)
        self.assertIn(SC_ALT, story)

    def test_jsonld_product_image_is_sc_file(self):
        html = self.client.get("/").get_data(as_text=True)
        blocks = [
            json.loads(m)
            for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, flags=re.S)
        ]
        graph = next(b for b in blocks if "@graph" in b)["@graph"]
        sc = next(p for p in graph if p.get("name") == "Salted Caramel Chocolate Pecan")
        self.assertTrue(sc["image"].endswith("/static/images/salted_caramel.jpg"))

    def test_sc_blog_hero_alt(self):
        html = self.client.get("/blog/salted-caramel-pecan-cookies").get_data(as_text=True)
        self.assertIn(
            f'src="/static/images/blog/salted-caramel-chocolate-pecan-cookies-austin.jpg" alt="{SC_HERO_ALT}"',
            html,
        )
        self.assertEqual(
            seo_overrides.HERO_ALT["salted-caramel-chocolate-pecan-cookies-austin.jpg"], SC_HERO_ALT
        )
        self.assertEqual(
            seo_overrides.HERO_DIMS["salted-caramel-chocolate-pecan-cookies-austin.jpg"], (1600, 1067)
        )


if __name__ == "__main__":
    unittest.main()
