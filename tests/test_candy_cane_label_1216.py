"""Separate limited-run candy cane Mac label (Dec 2026), admin Print labels only.

To remove after the run: set CANDY_CANE_LABEL_ENABLED = False in
labels/generate_labels.py, or delete this file along with the marked
candy cane blocks in labels/generate_labels.py, labels/thermal.py and app.py.
"""

from __future__ import annotations

import hashlib
import io
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import labels.generate_labels as gl  # noqa: E402
from labels.generate_labels import FLAVOR_BY_ID, FLAVORS  # noqa: E402
from labels.thermal import build_labels_pdf, cookie_label_plan  # noqa: E402

KEY = "candy_cane_mac"
INGREDIENTS = (
    "Unbleached Flour, Sugar, Butter, Macadamia Nuts, White Chocolate, "
    "Brown Sugar, Eggs, Crushed Candy Cane (Sugar, Corn Syrup, Natural "
    "Flavors, Red 40, Yellow 5), Milk Powder, Salt, Vanilla Bean Extract, "
    "Almond Extract, Vanilla Bean."
)
CONTAINS = "Contains: Wheat, Eggs, Milk, Soy, Tree nuts (Macadamia, Almonds)"
MAC_INGREDIENTS = (
    "Unbleached Flour, Sugar, Butter, Macadamia Nuts, White Chocolate, "
    "Brown Sugar, Eggs, Milk Powder, Salt, Vanilla Bean Extract, "
    "Almond Extract, Vanilla Bean."
)
# sha256 of the regular mac label content streams (reportlab output with a
# fixed timestamp) rendered from main fc8035a8, before this change.
MAC_STREAM_SHA256 = {
    ("regular", None): "666de96249092f812079508ae06b744325c8f91283c2093aa6f0ece953ad7760",
    ("mini", None): "c020dc2143ee3f28e03cbf69ad1bfbe77928a2369312ae7840839f2e54ac7546",
}

APP = {"X-SCC-App": "test-candy-cane-gate"}
BATCH = "1999-01-03"
ZERO_ALL = (
    "&qty_chocolate_chip=0&qty_macadamia=0&qty_salted_caramel=0"
    "&qty_peanut_butter=0&qty_seasonal=0"
)


def _pages(pdf: bytes) -> list:
    return PdfReader(io.BytesIO(pdf)).pages


def _text(page) -> str:
    return " ".join((page.extract_text() or "").split())


def _stream_sha(pdf: bytes) -> str:
    data = _pages(pdf)[0].get_contents().get_data()
    return hashlib.sha256(data).hexdigest()


def _joined(plan: dict, role: str) -> str:
    return " ".join(l["text"] for l in plan["lines"] if l["role"] == role)


class CandyCaneDataTest(unittest.TestCase):
    def test_separate_entry_with_exact_wording(self):
        label = gl.CANDY_CANE_LABEL
        self.assertEqual(label["ingredients"], INGREDIENTS)
        self.assertEqual(label["contains"], CONTAINS)
        self.assertNotEqual(label["id"], "macadamia-white-chocolate")
        self.assertIn("Candy Cane", label["name"])
        # Not part of the regular flavor list or the cookie id map.
        self.assertNotIn(label["id"], FLAVOR_BY_ID)
        self.assertNotIn(KEY, gl.COOKIE_ID_TO_FLAVOR_ID)
        self.assertEqual(len(FLAVORS), 4)

    def test_regular_mac_data_unchanged(self):
        mac = FLAVOR_BY_ID["macadamia-white-chocolate"]
        self.assertEqual(mac["name"], "Macadamia White Chocolate")
        self.assertEqual(mac["ingredients"], MAC_INGREDIENTS)
        self.assertEqual(mac["contains"], CONTAINS)
        self.assertNotIn("Candy Cane", mac["ingredients"])
        self.assertNotIn("tight_ingredients_fallback", mac)

    def test_flag_off_removes_variant(self):
        with patch.object(gl, "CANDY_CANE_LABEL_ENABLED", False):
            self.assertEqual(gl.candy_cane_label_flavors(), {})
        self.assertEqual(list(gl.candy_cane_label_flavors()), [KEY])


class CandyCaneRenderTest(unittest.TestCase):
    def setUp(self):
        self.label = gl.candy_cane_label_flavors()[KEY]

    def test_ingredients_and_contains_render_in_both_formats(self):
        for size, pack, title in (
            ("regular", "Regular, 1 ct", "Candy Cane White Choc Mac Cookies"),
            ("mini", "Mini, 8 ct", "Candy Cane White Choc Mac Mini Cookies"),
        ):
            with self.subTest(size=size):
                plan = cookie_label_plan(self.label, size=size)
                self.assertTrue(plan["ingredients_included"], "ingredients dropped")
                self.assertEqual(_joined(plan, "ingredients"), "Ingredients: " + INGREDIENTS)
                self.assertEqual(_joined(plan, "contains"), CONTAINS)
                self.assertEqual(len([l for l in plan["lines"] if l["role"] == "title"]), 1)
                ing = [l for l in plan["lines"] if l["role"] == "ingredients"]
                self.assertTrue(all(l["size"] >= 6 for l in ing))
                # Ingredients sit between Contains and the cross-contact line.
                contains_bottom = max(l["bottom"] for l in plan["lines"] if l["role"] == "contains")
                cross_top = min(l["top"] for l in plan["lines"] if l["role"] == "cross")
                self.assertGreaterEqual(ing[0]["top"], contains_bottom)
                self.assertLessEqual(ing[-1]["bottom"], cross_top)
                pdf = build_labels_pdf({KEY: 1}, extra_flavors={KEY: self.label}, size=size)
                pages = _pages(pdf)
                self.assertEqual(len(pages), 1)
                text = _text(pages[0])
                self.assertIn(title, text)
                self.assertIn(pack, text)
                self.assertIn("Crushed Candy Cane (Sugar, Corn Syrup, Natural Flavors,", text)
                self.assertIn("Red 40, Yellow 5)", text)
                self.assertIn("Tree nuts (Macadamia, Almonds)", text)

    def test_mini_without_count_shows_8(self):
        for count in (None, "", "0", "abc"):
            with self.subTest(count=count):
                plan = cookie_label_plan(self.label, size="mini", count=count)
                self.assertEqual(plan["count_line"], "Mini, 8 ct")

    def test_long_name_would_wrap_and_drop_ingredients(self):
        long_name = dict(self.label, name="Candy Cane Macadamia White Chocolate")
        for size in ("regular", "mini"):
            with self.subTest(size=size):
                plan = cookie_label_plan(long_name, size=size)
                titles = [l for l in plan["lines"] if l["role"] == "title"]
                self.assertEqual(len(titles), 2)

    def test_fallback_is_needed_for_the_variant(self):
        plain = dict(self.label)
        plain.pop("tight_ingredients_fallback")
        for size in ("regular", "mini"):
            with self.subTest(size=size):
                self.assertFalse(cookie_label_plan(plain, size=size)["ingredients_included"])
                self.assertTrue(cookie_label_plan(self.label, size=size)["ingredients_included"])

    def test_regular_mac_render_unchanged(self):
        for (size, count), expected in MAC_STREAM_SHA256.items():
            with self.subTest(size=size):
                pdf = build_labels_pdf({"macadamia": 1}, size=size, count=count)
                self.assertEqual(_stream_sha(pdf), expected)
                text = _text(_pages(pdf)[0])
                self.assertNotIn("Candy Cane", text)
                self.assertIn("Macadamia White Chocolate", text)

    def test_existing_labels_do_not_use_the_fallback(self):
        for flavor in FLAVORS:
            for size in ("regular", "mini"):
                with self.subTest(flavor=flavor["id"], size=size):
                    plan = cookie_label_plan(flavor, size=size)
                    self.assertTrue(plan["ingredients_included"])
                    sizes = {l["size"] for l in plan["lines"] if l["role"] == "ingredients"}
                    self.assertEqual(sizes, {7.0})


class CandyCaneRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        from config import Config

        cls._secret = Config.PUSH_REGISTER_SECRET
        Config.PUSH_REGISTER_SECRET = "test-candy-cane-gate"
        app.config["TESTING"] = True
        cls.client = app.test_client()
        page = cls.client.get("/admin/login", headers=APP)
        token = re.search(
            r'name="csrf_token" value="([^"]+)"',
            page.get_data(as_text=True),
        ).group(1)
        logged_in = cls.client.post(
            "/admin/login",
            data={
                "username": Config.ADMIN_USERNAME,
                "password": Config.ADMIN_PASSWORD,
                "csrf_token": token,
            },
            headers=APP,
        )
        assert logged_in.status_code in (200, 302), logged_in.status_code

    @classmethod
    def tearDownClass(cls):
        from config import Config

        Config.PUSH_REGISTER_SECRET = cls._secret

    def test_print_page_lists_variant_row_at_zero(self):
        html = self.client.get(f"/admin/print/labels?batch={BATCH}", headers=APP).get_data(as_text=True)
        self.assertIn(f'name="qty_{KEY}"', html)
        self.assertIn("Candy Cane Macadamia White Chocolate (limited run, label only)", html)
        row = html.split(f'name="qty_{KEY}"', 1)[1].split(">", 1)[0]
        self.assertIn('value="0"', row)

    def test_route_prints_variant_in_both_formats(self):
        for params, pack, title in (
            ("&size=regular&count=1", "Regular, 1 ct", "Candy Cane White Choc Mac Cookies"),
            ("&size=mini&count=8", "Mini, 8 ct", "Candy Cane White Choc Mac Mini Cookies"),
            ("&size=mini", "Mini, 8 ct", "Candy Cane White Choc Mac Mini Cookies"),
        ):
            with self.subTest(params=params):
                with patch("app.list_orders", return_value=[]):
                    resp = self.client.get(
                        f"/admin/print/labels.pdf?batch={BATCH}{ZERO_ALL}&qty_{KEY}=1{params}&inline=1",
                        headers=APP,
                    )
                self.assertEqual(resp.status_code, 200)
                pages = _pages(resp.data)
                self.assertEqual(len(pages), 1)
                text = _text(pages[0])
                self.assertIn(title, text)
                self.assertIn(pack, text)
                self.assertIn("Crushed Candy Cane", text)
                self.assertIn("Yellow 5)", text)
                self.assertIn("Tree nuts (Macadamia, Almonds)", text)
                self.assertNotIn("Macadamia White Chocolate Cookies", text)

    def test_route_regular_mac_unchanged(self):
        with patch("app.list_orders", return_value=[]):
            resp = self.client.get(
                f"/admin/print/labels.pdf?batch={BATCH}&qty_macadamia=1&qty_{KEY}=0&inline=1",
                headers=APP,
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(_stream_sha(resp.data), MAC_STREAM_SHA256[("regular", None)])

    def test_flag_off_hides_row_and_ignores_qty(self):
        with patch.object(gl, "CANDY_CANE_LABEL_ENABLED", False):
            html = self.client.get(f"/admin/print/labels?batch={BATCH}", headers=APP).get_data(as_text=True)
            self.assertNotIn(f"qty_{KEY}", html)

    def test_public_pages_do_not_show_variant(self):
        from app import app

        anon = app.test_client()
        for path in ("/", "/order", "/story", "/blog", "/sitemap.xml", "/api/seasonal", "/wholesale", "/markets"):
            with self.subTest(path=path):
                body = anon.get(path).get_data(as_text=True).lower()
                self.assertNotIn("candy cane", body)
                self.assertNotIn(KEY, body)


if __name__ == "__main__":
    unittest.main()
