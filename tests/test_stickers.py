"""2×2 in round logo stickers."""

from __future__ import annotations

import io
import math
import re
import sys
import unittest
from pathlib import Path

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from labels.stickers import (  # noqa: E402
    PAGE,
    QTY_DEFAULT,
    QTY_MAX,
    QTY_MIN,
    build_stickers_pdf,
    clamp_sticker_qty,
    iter_logo_page_points,
    logo_placement,
)
from labels.thermal import LABEL_H, LABEL_W  # noqa: E402

APP = {"X-SCC-App": "test-sticker-gate"}
BATCH = "1999-01-03"


def _pages(pdf: bytes) -> list:
    return PdfReader(io.BytesIO(pdf)).pages


def _contents(page) -> bytes:
    contents = page.get_contents()
    if contents is None:
        return b""
    return contents.get_data()


def _assert_sticker_page(test: unittest.TestCase, page) -> None:
    box = page.mediabox
    test.assertAlmostEqual(float(box.width), PAGE, places=2)
    test.assertAlmostEqual(float(box.height), PAGE, places=2)
    test.assertAlmostEqual(float(box.width), 144, places=2)
    test.assertAlmostEqual(float(box.height), 144, places=2)
    resources = page.get("/Resources") or {}
    xobjects = resources.get("/XObject")
    if xobjects:
        xobjects = xobjects.get_object()
        for name in xobjects:
            subtype = xobjects[name].get("/Subtype")
            test.assertNotEqual(str(subtype), "/Image", name)
    data = _contents(page)
    # Vector logo from static/brand/logo.svg, not a raster and not a stroked circle.
    test.assertIn(b"456.828", data)
    test.assertRegex(data, rb"(?:^|\s)f(?:\s|$)")
    test.assertNotIn(b"f*", data)
    test.assertNotRegex(data, rb"(?<![0-9.])S\b")
    # Pure black fill only. Gray would be a non-zero gray or RGB component.
    colors = re.findall(rb"(?<![0-9.])(\d*\.?\d+)(?: (\d*\.?\d+) (\d*\.?\d+))? (rg|g)\b", data)
    test.assertTrue(colors, "expected a black fill")
    for parts in colors:
        nums = [p for p in parts[:3] if p]
        test.assertTrue(all(float(n) == 0.0 for n in nums), parts)


class StickerPdfTest(unittest.TestCase):
    def test_page_size_and_count(self):
        pages = _pages(build_stickers_pdf(4))
        self.assertEqual(len(pages), 4)
        for page in pages:
            _assert_sticker_page(self, page)

    def test_default_quantity(self):
        self.assertEqual(len(_pages(build_stickers_pdf())), QTY_DEFAULT)

    def test_qty_is_clamped(self):
        self.assertEqual(clamp_sticker_qty(None), QTY_DEFAULT)
        self.assertEqual(clamp_sticker_qty(""), QTY_DEFAULT)
        self.assertEqual(clamp_sticker_qty("  "), QTY_DEFAULT)
        self.assertEqual(clamp_sticker_qty("nope"), QTY_DEFAULT)
        self.assertEqual(clamp_sticker_qty("10.5"), QTY_DEFAULT)
        self.assertEqual(clamp_sticker_qty(0), QTY_MIN)
        self.assertEqual(clamp_sticker_qty(-3), QTY_MIN)
        self.assertEqual(clamp_sticker_qty("0"), QTY_MIN)
        self.assertEqual(clamp_sticker_qty(1), 1)
        self.assertEqual(clamp_sticker_qty("15"), 15)
        self.assertEqual(clamp_sticker_qty(QTY_MAX), QTY_MAX)
        self.assertEqual(clamp_sticker_qty(QTY_MAX + 1), QTY_MAX)
        self.assertEqual(clamp_sticker_qty("999"), QTY_MAX)
        self.assertEqual(len(_pages(build_stickers_pdf(0))), QTY_MIN)
        self.assertEqual(len(_pages(build_stickers_pdf(QTY_MAX + 50))), QTY_MAX)
        self.assertEqual(len(_pages(build_stickers_pdf("7"))), 7)

    def test_logo_is_86_percent_wide_and_centered(self):
        scale, x, y = logo_placement()
        logo_w = 832.0 * scale
        logo_h = 792.0 * scale
        self.assertAlmostEqual(logo_w / PAGE, 0.86, places=5)
        self.assertAlmostEqual(x, (PAGE - logo_w) / 2.0, places=5)
        self.assertAlmostEqual(y, (PAGE - logo_h) / 2.0, places=5)
        self.assertAlmostEqual(x, 10.08, places=2)

    def test_logo_stays_inside_the_circle(self):
        farthest = 0.0
        for px, py in iter_logo_page_points():
            farthest = max(farthest, math.hypot(px - PAGE / 2.0, py - PAGE / 2.0))
        # The round label is the page. Ink stays inside with a real margin.
        self.assertLess(farthest, PAGE / 2.0 - 4.0)
        self.assertGreater(farthest, 40.0)


class StickerRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        from config import Config

        cls._secret = Config.PUSH_REGISTER_SECRET
        Config.PUSH_REGISTER_SECRET = "test-sticker-gate"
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

    def test_auth_required(self):
        from app import app

        stranger = app.test_client()
        hidden = stranger.get("/admin/print/stickers.pdf?qty=3")
        self.assertEqual(hidden.status_code, 404)
        hidden_form = stranger.get("/admin/print/labels")
        self.assertEqual(hidden_form.status_code, 404)
        needs_login = stranger.get("/admin/print/stickers.pdf?qty=3", headers=APP)
        self.assertEqual(needs_login.status_code, 302)
        self.assertIn("/admin/login", needs_login.headers["Location"])

    def test_download_clamps_qty(self):
        cases = {
            "": QTY_DEFAULT,
            "1": 1,
            "10": 10,
            "200": QTY_MAX,
            "0": QTY_MIN,
            "-4": QTY_MIN,
            "201": QTY_MAX,
            "999": QTY_MAX,
            "abc": QTY_DEFAULT,
        }
        for raw, expected in cases.items():
            query = "/admin/print/stickers.pdf"
            if raw != "":
                query += f"?qty={raw}"
            resp = self.client.get(query, headers=APP)
            self.assertEqual(resp.status_code, 200, raw)
            self.assertEqual(resp.mimetype, "application/pdf")
            disposition = resp.headers["Content-Disposition"]
            self.assertIn("attachment", disposition)
            self.assertIn("logo-stickers-2in.pdf", disposition)
            pages = _pages(resp.data)
            self.assertEqual(len(pages), expected, raw)
            _assert_sticker_page(self, pages[0])

    def test_print_page_has_sticker_controls(self):
        html = self.client.get(
            f"/admin/print/labels?batch={BATCH}",
            headers=APP,
        ).get_data(as_text=True)
        self.assertIn("Print stickers", html)
        self.assertIn('name="qty"', html)
        self.assertIn('action="/admin/print/stickers.pdf"', html)
        self.assertIn("2×2 in (50×50 mm)", html)
        self.assertIn("actual size", html)
        self.assertIn("no dithering", html)
        self.assertIn("label calibration", html)
        self.assertIn("Cookie label (single)", html)
        self.assertIn("Mini pack label (8 ct)", html)

    def test_dashboard_links_stickers(self):
        html = self.client.get("/admin", headers=APP).get_data(as_text=True)
        self.assertIn("Print labels", html)
        self.assertIn("Print stickers", html)
        self.assertIn("#stickers", html)

    def test_labels_route_unchanged(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        disposition = resp.headers["Content-Disposition"]
        self.assertIn("attachment", disposition)
        self.assertIn("labels-4x2.pdf", disposition)
        self.assertNotIn("logo-stickers", disposition)
        pages = _pages(resp.data)
        self.assertGreaterEqual(len(pages), 1)
        box = pages[0].mediabox
        self.assertAlmostEqual(float(box.width), LABEL_W, places=2)
        self.assertAlmostEqual(float(box.height), LABEL_H, places=2)
        self.assertAlmostEqual(float(box.width), 288, places=2)
        self.assertAlmostEqual(float(box.height), 144, places=2)

    def test_inline_sticker_pdf_is_still_2x2(self):
        resp = self.client.get(
            "/admin/print/stickers.pdf?qty=4&inline=1",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        disposition = resp.headers["Content-Disposition"]
        self.assertIn("inline", disposition.lower())
        self.assertNotIn("attachment", disposition.lower())
        self.assertIn("logo-stickers-2in.pdf", disposition)
        pages = _pages(resp.data)
        self.assertEqual(len(pages), 4)
        for page in pages:
            _assert_sticker_page(self, page)

    def test_sticker_section_offers_direct_print(self):
        html = self.client.get(
            f"/admin/print/labels?batch={BATCH}",
            headers=APP,
        ).get_data(as_text=True)
        self.assertIn('id="sticker-print" hidden', html)
        self.assertIn("Print stickers", html)
        self.assertIn('action="/admin/print/stickers.pdf"', html)
        self.assertIn("testHeightMm: 50.8", html)
        self.assertIn('inline: "1"', html)


if __name__ == "__main__":
    unittest.main()
