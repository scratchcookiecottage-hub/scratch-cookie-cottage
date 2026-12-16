"""Separate print paths on admin Print labels (Dec 16, 2026).

Custom flavor labels (/admin/print/custom-labels.pdf) never include order
packing labels, and paid-order labels (/admin/print/order-labels.pdf) never
include flavor labels. The old combined /admin/print/labels.pdf is kept for
old links only.
"""

from __future__ import annotations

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

APP = {"X-SCC-App": "test-label-paths-gate"}
BATCH = "1999-01-03"
KEY = "candy_cane_mac"
DISCLOSURE = "THIS PRODUCT WAS PRODUCED"

ORDERS = [
    {
        "customer_name": name,
        "order_number": number,
        "fulfillment": "pickup",
        "pickup_day": "sunday",
        "pickup_date": "2026-12-20",
        "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm.",
        "items": [{
            "kind": "single",
            "qty": qty,
            "name": "Macadamia White Chocolate (individual)",
            "cookie_id": "macadamia",
            "cookies_per_unit": 1,
        }],
    }
    for name, number, qty in (
        ("Alpha Ames", "SCC-PATH-1", 2),
        ("Bravo Bell", "SCC-PATH-2", 3),
        ("Charlie Cole", "SCC-PATH-3", 1),
    )
]
ORDER_MARKS = ("SCC-PATH-1", "SCC-PATH-2", "SCC-PATH-3")


def _pages(pdf: bytes) -> list:
    return PdfReader(io.BytesIO(pdf)).pages


def _text(page) -> str:
    return " ".join((page.extract_text() or "").split())


def _is_packing(text: str) -> bool:
    return any(mark in text for mark in ORDER_MARKS)


class LabelPrintPathsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        from config import Config

        cls._secret = Config.PUSH_REGISTER_SECRET
        Config.PUSH_REGISTER_SECRET = "test-label-paths-gate"
        app.config["TESTING"] = True
        cls.client = app.test_client()
        page = cls.client.get("/admin/login", headers=APP)
        token = re.search(
            r'name="csrf_token" value="([^"]+)"', page.get_data(as_text=True)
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

    def _get(self, path, orders=ORDERS):
        with patch("app.list_orders", return_value=list(orders)):
            return self.client.get(path, headers=APP)

    def _pdf_texts(self, path, orders=ORDERS):
        resp = self._get(path, orders)
        self.assertEqual(resp.status_code, 200, path)
        self.assertEqual(resp.mimetype, "application/pdf", path)
        return [_text(p) for p in _pages(resp.data)]

    # --- custom path -------------------------------------------------
    def test_custom_two_candy_cane_gives_exactly_two_labels_and_no_orders(self):
        for size, pack in (("&size=regular&count=1", "Regular, 1 ct"), ("&size=mini&count=8", "Mini, 8 ct")):
            with self.subTest(size=size):
                texts = self._pdf_texts(
                    f"/admin/print/custom-labels.pdf?batch={BATCH}&qty_{KEY}=2{size}&inline=1"
                )
                self.assertEqual(len(texts), 2)
                for text in texts:
                    self.assertIn("Candy Cane White Choc Mac", text)
                    self.assertIn(pack, text)
                    self.assertFalse(_is_packing(text), text)

    def test_custom_with_other_rows_zero_still_exactly_two(self):
        zeros = "".join(
            f"&qty_{k}=0" for k in ("chocolate_chip", "macadamia", "salted_caramel", "peanut_butter", "seasonal")
        )
        texts = self._pdf_texts(
            f"/admin/print/custom-labels.pdf?batch={BATCH}{zeros}&qty_{KEY}=2&size=regular&count=1"
        )
        self.assertEqual(len(texts), 2)

    def test_custom_missing_qty_does_not_fall_back_to_ordered_counts(self):
        # Orders contain 6 macadamia cookies. With no qty sent, nothing prints.
        resp = self._get(f"/admin/print/custom-labels.pdf?batch={BATCH}")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/admin/print/labels", resp.headers["Location"])
        resp = self._get(f"/admin/print/custom-labels.pdf?batch={BATCH}&qty_macadamia=")
        self.assertEqual(resp.status_code, 302)

    def test_custom_never_contains_packing_labels(self):
        texts = self._pdf_texts(
            f"/admin/print/custom-labels.pdf?batch={BATCH}&qty_macadamia=3&qty_chocolate_chip=1"
        )
        self.assertEqual(len(texts), 4)
        for text in texts:
            self.assertIn(DISCLOSURE, text)
            self.assertFalse(_is_packing(text), text)
            for name in ("ALPHA AMES", "BRAVO BELL", "CHARLIE COLE"):
                self.assertNotIn(name, text)

    def test_custom_ignores_order_parameters(self):
        texts = self._pdf_texts(
            f"/admin/print/custom-labels.pdf?batch={BATCH}&qty_{KEY}=2&orders=1&include_orders=1&mode=combined"
        )
        self.assertEqual(len(texts), 2)
        self.assertFalse(any(_is_packing(t) for t in texts))

    # --- orders path -------------------------------------------------
    def test_orders_path_gives_only_packing_labels_one_per_paid_order(self):
        texts = self._pdf_texts(
            f"/admin/print/order-labels.pdf?batch={BATCH}&inline=1"
        )
        self.assertEqual(len(texts), len(ORDERS))
        for text, mark in zip(texts, ORDER_MARKS):
            self.assertIn(mark, text)
            self.assertNotIn(DISCLOSURE, text)
            self.assertNotIn("Regular, 1 ct", text)

    def test_orders_path_ignores_flavor_quantities(self):
        texts = self._pdf_texts(
            f"/admin/print/order-labels.pdf?batch={BATCH}&qty_{KEY}=2&qty_macadamia=5&size=mini&count=8"
        )
        self.assertEqual(len(texts), len(ORDERS))
        for text in texts:
            self.assertTrue(_is_packing(text), text)
            self.assertNotIn(DISCLOSURE, text)
            self.assertNotIn("Candy Cane", text)

    def test_orders_path_with_no_orders_redirects(self):
        resp = self._get(f"/admin/print/order-labels.pdf?batch={BATCH}", orders=[])
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/admin/print/labels", resp.headers["Location"])

    def test_custom_still_prints_when_batch_has_no_orders(self):
        texts = self._pdf_texts(
            f"/admin/print/custom-labels.pdf?batch={BATCH}&qty_{KEY}=2", orders=[]
        )
        self.assertEqual(len(texts), 2)

    # --- page ----------------------------------------------------------
    def test_page_shows_both_sections_and_custom_forms_use_custom_path(self):
        html = self._get(f"/admin/print/labels?batch={BATCH}").get_data(as_text=True)
        self.assertIn("Print paid orders", html)
        self.assertIn("Print custom labels", html)
        self.assertIn('id="orders-label-form"', html)
        self.assertIn('action="/admin/print/order-labels.pdf"', html)
        self.assertEqual(html.count('action="/admin/print/custom-labels.pdf"'), 2)
        self.assertNotIn('action="/admin/print/labels.pdf"', html)
        self.assertIn(f'name="qty_{KEY}"', html)
        self.assertIn('name="size" value="regular"', html)
        self.assertIn('name="size" value="mini"', html)
        # Every custom row starts at 0, even though the batch has orders.
        for tag in re.findall(r'<input\s+class="label-qty"[^>]*>', html, re.S):
            self.assertIn('value="0"', tag)
        self.assertIn("Macadamia White Chocolate", html)

    def test_new_routes_need_app_gate_and_login(self):
        from app import app

        for path in ("/admin/print/custom-labels.pdf", "/admin/print/order-labels.pdf"):
            with self.subTest(path=path):
                # Fresh clients: a gated app request stamps the scc_app cookie.
                self.assertEqual(app.test_client().get(path).status_code, 404)
                resp = app.test_client().get(path, headers=APP)
                self.assertEqual(resp.status_code, 302)
                self.assertIn("/admin/login", resp.headers["Location"])

    def test_old_combined_url_still_combined_for_old_links(self):
        texts = self._pdf_texts(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1&qty_macadamia=0"
        )
        self.assertEqual(len(texts), len(ORDERS) + 1)
        self.assertTrue(all(_is_packing(t) for t in texts[: len(ORDERS)]))


if __name__ == "__main__":
    unittest.main()
