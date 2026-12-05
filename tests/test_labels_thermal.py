"""4×2 thermal cookie and packing labels."""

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

from reportlab.pdfgen import canvas  # noqa: E402

from labels.generate_labels import (  # noqa: E402
    COOKIE_ID_TO_FLAVOR_ID,
    DISCLOSURE,
    DSHS_ID,
    FLAVORS,
    PRODUCER_LINE,
    contains_from_ingredients,
)
from labels.thermal import (  # noqa: E402
    LABEL_H,
    LABEL_W,
    build_labels_pdf,
    cookie_label_plan,
    draw_cookie_label,
    draw_packing_label,
)

APP = {"X-SCC-App": "test-thermal-gate"}
BATCH = "1999-01-03"


def _pages(pdf: bytes) -> list:
    return PdfReader(io.BytesIO(pdf)).pages


def _text(page) -> str:
    return " ".join((page.extract_text() or "").split())


class _RecordingCanvas(canvas.Canvas):
    """Records the text actually drawn, with the font size in force."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ops = []
        self._font = ""
        self._size = 0

    def setFont(self, psfontname, size, leading=None):
        self._font = psfontname
        self._size = size
        super().setFont(psfontname, size, leading)

    def _record(self, text):
        self.ops.append((self._font, self._size, text))

    def drawString(self, x, y, text, **kwargs):
        self._record(text)
        super().drawString(x, y, text, **kwargs)

    def drawRightString(self, x, y, text, **kwargs):
        self._record(text)
        super().drawRightString(x, y, text, **kwargs)

    def drawCentredString(self, x, y, text, **kwargs):
        self._record(text)
        super().drawCentredString(x, y, text, **kwargs)


def _drawn(flavor, **kwargs):
    recorder = _RecordingCanvas(io.BytesIO(), pagesize=(LABEL_W, LABEL_H))
    plan = draw_cookie_label(recorder, flavor, **kwargs)
    return plan, recorder.ops


def _assert_thermal_page(test: unittest.TestCase, page) -> None:
    box = page.mediabox
    test.assertAlmostEqual(float(box.width), LABEL_W, places=2)
    test.assertAlmostEqual(float(box.height), LABEL_H, places=2)
    test.assertAlmostEqual(float(box.width), 288, places=2)
    test.assertAlmostEqual(float(box.height), 144, places=2)
    resources = page.get("/Resources") or {}
    xobjects = resources.get("/XObject")
    if xobjects:
        xobjects = xobjects.get_object()
        for name in xobjects:
            subtype = xobjects[name].get("/Subtype")
            test.assertNotEqual(str(subtype), "/Image", name)


class ThermalPdfTest(unittest.TestCase):
    def test_cookie_page_count_and_size(self):
        pdf = build_labels_pdf({
            "chocolate_chip": 2,
            "macadamia": 1,
            "salted_caramel": 0,
            "peanut_butter": 3,
        })
        pages = _pages(pdf)
        self.assertEqual(len(pages), 6)
        for page in pages:
            _assert_thermal_page(self, page)

    def test_many_cookies_are_one_page_each(self):
        pages = _pages(build_labels_pdf({"chocolate_chip": 11}))
        self.assertEqual(len(pages), 11)
        for page in pages:
            _assert_thermal_page(self, page)

    def test_packing_then_cookies_page_count(self):
        slips = [
            {"name": "Ada", "order_number": "SCC-1", "fulfillment": "Pickup", "when": "Saturday", "lines": ["1× Chip"]},
            {"name": "Grace", "order_number": "SCC-2", "fulfillment": "Delivery", "when": "Sunday", "lines": ["2× Miso"]},
        ]
        pages = _pages(build_labels_pdf({"macadamia": 2}, order_slips=slips))
        self.assertEqual(len(pages), 4)
        for page in pages:
            _assert_thermal_page(self, page)
        self.assertIn("ADA", _text(pages[0]))
        self.assertIn("GRACE", _text(pages[1]))
        self.assertNotIn(DISCLOSURE, _text(pages[0]))
        self.assertIn(DISCLOSURE, _text(pages[2]))
        self.assertIn(DISCLOSURE, _text(pages[3]))

    def test_each_flavor_renders_with_disclosure_and_dshs(self):
        by_cookie = {flavor_id: cookie_id for cookie_id, flavor_id in COOKIE_ID_TO_FLAVOR_ID.items()}
        for flavor in FLAVORS:
            with self.subTest(flavor=flavor["id"]):
                pages = _pages(build_labels_pdf({by_cookie[flavor["id"]]: 1}))
                self.assertEqual(len(pages), 1)
                _assert_thermal_page(self, pages[0])
                text = _text(pages[0])
                self.assertIn(DISCLOSURE, text)
                self.assertIn(PRODUCER_LINE, text)
                self.assertIn(f"#{DSHS_ID}", text)
                self.assertIn("Cookie", text)
                self.assertIn(flavor["name"], text)
                allergen = flavor["contains"].split(":", 1)[1].strip()
                self.assertIn(allergen, text)
                self.assertIn("Contains:", text)
                self.assertIn("Regular, 1 ct", text)
                self.assertIn("Scratch Cookie Cottage", text)
                self.assertNotIn("Net Wt", text)
                self.assertNotIn("Mini Cookies", text)

    def test_no_net_weight_anywhere(self):
        root = Path(__file__).resolve().parents[1]
        needles = ("Net Wt", "net_wt", "DEFAULT_NET_WEIGHTS", "3.17 oz", "90 g")
        paths = list((root / "labels").glob("*.py"))
        paths += list((root / "templates").rglob("*.html"))
        paths += list((root / "tests").glob("*.py"))
        paths.append(root / "README.md")
        paths.append(root / "app.py")
        paths.append(root / "static" / "js" / "admin-print.js")
        for path in paths:
            if path.resolve() == Path(__file__).resolve():
                continue
            source = path.read_text()
            for needle in needles:
                self.assertNotIn(needle, source, f"{path.relative_to(root)} contains {needle}")
        cookie_for_flavor = {fid: cid for cid, fid in COOKIE_ID_TO_FLAVOR_ID.items()}
        for flavor in FLAVORS:
            for size, line in (("regular", "Regular, 1 ct"), ("mini", "Mini, 8 ct")):
                with self.subTest(flavor=flavor["id"], size=size):
                    text = _text(_pages(build_labels_pdf(
                        {cookie_for_flavor[flavor["id"]]: 1},
                        size=size,
                    ))[0])
                    self.assertIn(line, text)
                    self.assertNotIn("Net Wt", text)
                    self.assertNotIn("90 g", text)
                    self.assertNotIn("3.17", text)

    def test_count_lines_and_product_names(self):
        regular = _text(_pages(build_labels_pdf({"peanut_butter": 1}))[0])
        self.assertIn("White Miso Peanut Butter Cookies", regular)
        self.assertIn("Regular, 1 ct", regular)
        self.assertIn("Scratch Cookie Cottage", regular)
        self.assertNotIn("Net Wt", regular)
        mini = _text(_pages(build_labels_pdf({"peanut_butter": 1}, size="mini"))[0])
        self.assertIn("White Miso Peanut Butter Mini Cookies", mini)
        self.assertIn("Mini, 8 ct", mini)
        self.assertNotIn("Regular, 1 ct", mini)
        self.assertNotIn("Net Wt", mini)

    def test_minimum_font_sizes_and_exact_disclosure(self):
        for flavor in FLAVORS:
            for size in ("regular", "mini"):
                with self.subTest(flavor=flavor["id"], size=size):
                    plan, ops = _drawn(flavor, size=size)
                    self.assertEqual([op[2] for op in ops], [line["text"] for line in plan["lines"]])
                    self.assertEqual([op[1] for op in ops], [line["size"] for line in plan["lines"]])
                    for _font, size_pt, _text_line in ops:
                        self.assertGreaterEqual(size_pt, 6)
                    disclosure = [line for line in plan["lines"] if line["role"] == "disclosure"]
                    contains = [line for line in plan["lines"] if line["role"] == "contains"]
                    dshs = [line for line in plan["lines"] if line["role"] == "dshs"]
                    self.assertEqual(" ".join(line["text"] for line in disclosure), DISCLOSURE)
                    self.assertTrue(all(line["size"] >= 7 and "Bold" in line["font"] for line in disclosure))
                    self.assertTrue(contains)
                    self.assertTrue(all(line["size"] >= 7 and "Bold" in line["font"] for line in contains))
                    self.assertEqual(dshs[0]["text"], f"DSHS ID #{DSHS_ID}")
                    self.assertEqual(dshs[0]["size"], 7)
                    titles = [line for line in plan["lines"] if line["role"] == "title"]
                    self.assertTrue(all(12 <= line["size"] <= 14 for line in titles))
                    self.assertIn("Made in a kitchen that also processes peanuts and tree nuts.", [
                        line["text"] for line in plan["lines"]
                    ])

    def test_tree_nuts_are_named_and_white_miso_lists_almonds(self):
        expected = {
            "brown-butter-chocolate-chip": [],
            "macadamia-white-chocolate": ["Macadamia", "Almonds"],
            "salted-caramel-chocolate-pecan": ["Pecans"],
            "white-miso-peanut-butter": ["Almonds"],
        }
        for flavor in FLAVORS:
            with self.subTest(flavor=flavor["id"]):
                contains = flavor["contains"]
                self.assertTrue(contains.startswith("Contains:"))
                for nut in expected[flavor["id"]]:
                    self.assertIn("Tree nuts", contains)
                    self.assertIn(nut, contains)
                if flavor["id"] == "white-miso-peanut-butter":
                    self.assertIn("Peanuts", contains)
                    self.assertIn("Almond Extract", flavor["ingredients"])
                    regenerated = contains_from_ingredients(flavor["ingredients"])
                    self.assertIn("Tree nuts (Almonds)", regenerated)
                    self.assertEqual(flavor["contains"], regenerated)
                text = _text(_pages(build_labels_pdf({
                    next(cid for cid, fid in COOKIE_ID_TO_FLAVOR_ID.items() if fid == flavor["id"]): 1,
                }))[0])
                self.assertIn(contains.split(":", 1)[1].strip(), text)

    def test_long_ingredients_are_dropped_not_shrunk(self):
        flavor = {
            "id": "too-long",
            "name": "Brown Butter Chocolate Chip",
            "contains": "Contains: Wheat, Eggs, Milk, Soy, Tree nuts (Pecans), Peanuts",
            "ingredients": " ".join(["Unbleached"] * 80),
        }
        plan, ops = _drawn(flavor)
        self.assertFalse(plan["ingredients_included"])
        drawn = " ".join(text for _font, _size, text in ops)
        self.assertNotIn("Unbleached", drawn)
        self.assertIn(DISCLOSURE, drawn)
        self.assertIn("Contains: Wheat, Eggs, Milk, Soy, Tree nuts (Pecans), Peanuts", drawn)
        self.assertTrue(all(size >= 6 for _font, size, _text in ops))
        self.assertTrue(all(size >= 7 for _font, size, text in ops if text.startswith("Contains:")))
        pages = _pages(build_labels_pdf({"custom": 1}, extra_flavors={"custom": flavor}))
        self.assertEqual(len(pages), 1)
        text = _text(pages[0])
        self.assertNotIn("Unbleached", text)
        self.assertIn(DISCLOSURE, text)

    def test_long_product_name_wraps_at_12_pt(self):
        flavor = {
            "id": "long-name",
            "name": "Extraordinarily Long Seasonal Brown Butter Pecan Macadamia",
            "contains": "Contains: Wheat",
            "ingredients": "Flour, Butter, Sugar.",
        }
        plan, ops = _drawn(flavor)
        titles = [line for line in plan["lines"] if line["role"] == "title"]
        self.assertGreaterEqual(len(titles), 2)
        self.assertTrue(all(line["size"] >= 12 for line in titles))
        drawn = " ".join(text for _font, _size, text in ops)
        self.assertIn("Extraordinarily Long Seasonal Brown Butter Pecan Macadamia Cookies", drawn)
        self.assertIn(DISCLOSURE, drawn)
        self.assertFalse(plan["ingredients_included"])
        self.assertNotIn("Flour, Butter, Sugar", drawn)
        self.assertTrue(all(size >= 6 for _font, size, _text in ops))

    def test_packing_label_shows_order_fields(self):
        slip = {
            "name": "Jane Example",
            "order_number": "SCC-261204-A1B2C3",
            "fulfillment": "Pickup",
            "when": "Sunday, December 20, 2026",
            "lines": [
                "1× 6-pack (3 Brown Butter Chocolate Chip, 2 Macadamia White Chocolate, 1 Salted Caramel Chocolate Pecan)",
                "2× White Miso Peanut Butter",
                "1× Brown Butter Chocolate Chip minis 8-pack",
            ],
        }
        pages = _pages(build_labels_pdf({}, order_slips=[slip]))
        self.assertEqual(len(pages), 1)
        _assert_thermal_page(self, pages[0])
        text = _text(pages[0])
        self.assertIn("JANE EXAMPLE", text)
        self.assertIn("SCC-261204-A1B2C3", text)
        self.assertIn("PICKUP", text)
        self.assertIn("SUN, DEC 20, 2026", text)
        self.assertIn("White Miso Peanut Butter", text)
        self.assertIn("6-pack", text)
        self.assertIn("minis 8-pack", text)
        self.assertNotIn("more", text)
        self.assertNotRegex(text, r"\d+ of \d+")
        self.assertNotIn(DISCLOSURE, text)

    def test_delivery_date_with_leading_zero(self):
        slip = {
            "name": "Sam",
            "order_number": "SCC-9",
            "fulfillment": "Delivery",
            "when": "Saturday, December 06, 2026",
            "lines": ["1× Brown Butter Chocolate Chip"],
        }
        text = _text(_pages(build_labels_pdf({}, order_slips=[slip]))[0])
        self.assertIn("DELIVERY", text)
        self.assertIn("SAT, DEC 6, 2026", text)

    def test_short_order_is_one_label_without_page_marker(self):
        slip = {
            "name": "Ada",
            "order_number": "SCC-SHORT",
            "fulfillment": "Pickup",
            "when": "Saturday",
            "lines": ["1× Brown Butter Chocolate Chip"],
        }
        pages = _pages(build_labels_pdf({}, order_slips=[slip]))
        self.assertEqual(len(pages), 1)
        text = _text(pages[0])
        self.assertIn("ADA", text)
        self.assertIn("SCC-SHORT", text)
        self.assertIn("PICKUP", text)
        self.assertIn("1× Brown Butter Chocolate Chip", text)
        self.assertNotRegex(text, r"\d+ of \d+")

    def test_long_order_continues_across_labels(self):
        lines = [f"{i}× Brown Butter Chocolate Chip" for i in range(1, 16)]
        slip = {
            "name": "Pat Overflow",
            "order_number": "SCC-OVERFLOW",
            "fulfillment": "Pickup",
            "when": "Saturday",
            "lines": lines,
        }
        pdf = build_labels_pdf({"macadamia": 1}, order_slips=[slip])
        pages = _pages(pdf)
        self.assertGreaterEqual(len(pages), 3)
        cookie = _text(pages[-1])
        self.assertIn(DISCLOSURE, cookie)
        self.assertIn("Macadamia White Chocolate", cookie)
        packing = pages[:-1]
        for page in packing:
            _assert_thermal_page(self, page)
            self.assertNotIn(DISCLOSURE, _text(page))
        n = len(packing)
        self.assertGreaterEqual(n, 2)
        combined = " ".join(_text(page) for page in packing)
        for index, page in enumerate(packing, start=1):
            text = _text(page)
            self.assertIn("PAT OVERFLOW", text)
            self.assertIn("SCC-OVERFLOW", text)
            self.assertIn(f"{index} of {n}", text)
            self.assertNotIn("see order list", text)
        for line in lines:
            found = re.findall(r"(?<!\d)" + re.escape(line), combined)
            self.assertEqual(found, [line], line)
        recorder = _RecordingCanvas(io.BytesIO(), pagesize=(LABEL_W, LABEL_H))
        self.assertEqual(draw_packing_label(recorder, slip), n)
        drawn = []
        for _font, size, text in recorder.ops:
            self.assertGreaterEqual(size, 6)
            self.assertGreaterEqual(size, 9)
            drawn.append(text)
        for index in range(1, n + 1):
            self.assertIn(f"{index} of {n}", drawn)

    def test_market_packing_label_shows_market_not_pickup(self):
        slip = {
            "name": "Market Pat",
            "order_number": "SCC-MKT-1",
            "fulfillment": "Market",
            "market": "Triangle Farmers Market",
            "when": "Sunday, December 06, 2026",
            "lines": ["1× Brown Butter Chocolate Chip"],
        }
        pages = _pages(build_labels_pdf({}, order_slips=[slip]))
        self.assertEqual(len(pages), 1)
        _assert_thermal_page(self, pages[0])
        text = _text(pages[0])
        self.assertIn("MARKET PAT", text)
        self.assertIn("SCC-MKT-1", text)
        self.assertIn("MARKET", text)
        self.assertIn("Triangle Farmers Market", text)
        self.assertIn("SUN, DEC 6, 2026", text)
        self.assertNotIn("PICKUP", text)
        self.assertNotRegex(text, r"\d+ of \d+")

    def test_stored_orders_map_market_pickup_and_delivery(self):
        from app import _order_slip_payloads

        slips = _order_slip_payloads([
            {
                "customer_name": "Market Pat",
                "order_number": "SCC-MKT-1",
                "fulfillment": "pickup",
                "pickup_day": "sunday",
                "pickup_date": "2026-12-06",
                "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm. extra napkins",
                "items": [],
            },
            {
                "customer_name": "Date Only",
                "order_number": "SCC-MKT-2",
                "fulfillment": "pickup",
                "pickup_day": "sunday",
                "pickup_date": "2026-12-13",
                "notes": "",
                "items": [],
            },
            {
                "customer_name": "Cottage Sam",
                "order_number": "SCC-PU-1",
                "fulfillment": "pickup",
                "pickup_day": "sunday",
                "pickup_date": "2026-12-27",
                "notes": "gate code",
                "items": [],
            },
            {
                "customer_name": "Driver Dee",
                "order_number": "SCC-DEL-1",
                "fulfillment": "delivery",
                "pickup_day": "saturday",
                "pickup_date": "2026-12-12",
                "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm",
                "items": [],
            },
        ])
        self.assertEqual(slips[0]["fulfillment"], "Market")
        self.assertEqual(slips[0]["market"], "Triangle Farmers Market")
        self.assertEqual(slips[1]["fulfillment"], "Market")
        self.assertEqual(slips[1]["market"], "Triangle Farmers Market")
        self.assertEqual(slips[2]["fulfillment"], "Pickup")
        self.assertEqual(slips[2]["market"], "")
        self.assertEqual(slips[3]["fulfillment"], "Delivery")
        self.assertEqual(slips[3]["market"], "")

    def test_huge_customer_name_is_an_error(self):
        slip = {
            "name": "Wolfeschlegelsteinhausenbergerdorff " * 8,
            "order_number": "SCC-LONG",
            "fulfillment": "Pickup",
            "when": "Saturday",
            "lines": ["1× Chip"],
        }
        with self.assertRaises(ValueError) as caught:
            build_labels_pdf({}, order_slips=[slip])
        self.assertIn("not shrunk", str(caught.exception))

    def test_empty_request_raises(self):
        with self.assertRaises(ValueError):
            build_labels_pdf({})
        with self.assertRaises(ValueError):
            build_labels_pdf({"chocolate_chip": 0}, order_slips=[])


class ThermalRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app
        from config import Config

        cls._secret = Config.PUSH_REGISTER_SECRET
        Config.PUSH_REGISTER_SECRET = "test-thermal-gate"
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
        hidden = stranger.get(f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1")
        self.assertEqual(hidden.status_code, 404)
        hidden_form = stranger.get(f"/admin/print/labels?batch={BATCH}")
        self.assertEqual(hidden_form.status_code, 404)
        needs_login = stranger.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1",
            headers=APP,
        )
        self.assertEqual(needs_login.status_code, 302)
        self.assertIn("/admin/login", needs_login.headers["Location"])

    def test_form_is_thermal_only(self):
        html = self.client.get(f"/admin/print/labels?batch={BATCH}", headers=APP).get_data(as_text=True)
        self.assertNotIn("Avery", html)
        self.assertNotIn("5163", html)
        self.assertNotIn("name=\"format\"", html)
        self.assertIn("MUNBYN", html)
        self.assertIn("4×2", html)
        self.assertIn("packing label", html)
        self.assertIn("Cookie label (single)", html)
        self.assertIn("Mini pack label (8 ct)", html)
        self.assertIn("label-gap calibration", html)
        self.assertIn("Actual size / 100%", html)
        self.assertIn('method="get"', html)
        self.assertNotIn("net_wt", html)
        self.assertNotIn("Net Wt", html)
        self.assertIn('id="regular-label-form"', html)
        self.assertIn('id="mini-label-form"', html)
        self.assertIn('name="size" value="regular"', html)
        self.assertIn('name="size" value="mini"', html)
        self.assertIn('name="count" value="1"', html)
        self.assertIn('name="count" value="8"', html)
        self.assertIn('id="regular-print"', html)
        self.assertIn('id="mini-print"', html)
        self.assertIn('id="regular-preview"', html)
        self.assertIn('id="mini-preview"', html)
        self.assertIn("/static/js/admin-print.js", html)
        self.assertEqual(html.count('inline: "1"'), 3)
        self.assertNotIn("data-default-count", html)
        self.assertNotIn("Switching size clears", html)
        self.assertNotIn('type="radio"', html)

    def test_pdf_download_ignores_format(self):
        texts = []
        for fmt in ("", "avery", "thermal", "nope"):
            query = f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=2&qty_macadamia=1"
            if fmt:
                query += f"&format={fmt}"
            resp = self.client.get(query, headers=APP)
            self.assertEqual(resp.status_code, 200, fmt)
            self.assertEqual(resp.mimetype, "application/pdf")
            disposition = resp.headers["Content-Disposition"]
            self.assertIn("attachment", disposition)
            self.assertIn("labels-4x2.pdf", disposition)
            pages = _pages(resp.data)
            self.assertEqual(len(pages), 3, fmt)
            for page in pages:
                _assert_thermal_page(self, page)
            texts.append(_text(pages[0]))
            self.assertIn(DISCLOSURE, _text(pages[0]))
        self.assertEqual(len(set(texts)), 1)

    def test_route_includes_packing_labels_before_cookies(self):
        orders = [{
            "customer_name": "Route Customer",
            "order_number": "SCC-ROUTE-1",
            "fulfillment": "pickup",
            "pickup_day": "sunday",
            "pickup_date": "2026-12-27",
            "items": [{
                "kind": "single",
                "qty": 2,
                "name": "White Miso Peanut Butter (individual)",
                "cookie_id": "peanut_butter",
                "cookies_per_unit": 1,
            }],
        }]
        with patch("app.list_orders", return_value=orders):
            resp = self.client.get(
                f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1&qty_peanut_butter=0",
                headers=APP,
            )
        self.assertEqual(resp.status_code, 200)
        pages = _pages(resp.data)
        self.assertEqual(len(pages), 2)
        for page in pages:
            _assert_thermal_page(self, page)
        packing = _text(pages[0])
        cookie = _text(pages[1])
        self.assertIn("ROUTE CUSTOMER", packing)
        self.assertIn("SCC-ROUTE-1", packing)
        self.assertIn("PICKUP", packing)
        self.assertNotIn("MARKET", packing)
        self.assertIn("SUN, DEC 27, 2026", packing)
        self.assertIn("White Miso Peanut Butter", packing)
        self.assertIn(DISCLOSURE, cookie)
        self.assertIn("Brown Butter Chocolate Chip Cookie", cookie)
        self.assertNotIn(DISCLOSURE, packing)

    def test_route_market_order_says_market_not_pickup(self):
        orders = [{
            "customer_name": "Market Pat",
            "order_number": "SCC-MKT-1",
            "fulfillment": "pickup",
            "pickup_day": "sunday",
            "pickup_date": "2026-12-06",
            "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm. extra napkins",
            "items": [{
                "kind": "single",
                "qty": 1,
                "name": "Brown Butter Chocolate Chip (individual)",
                "cookie_id": "chocolate_chip",
                "cookies_per_unit": 1,
            }],
        }]
        with patch("app.list_orders", return_value=orders):
            resp = self.client.get(
                f"/admin/print/labels.pdf?batch={BATCH}"
                "&qty_chocolate_chip=0&qty_macadamia=0&qty_salted_caramel=0"
                "&qty_peanut_butter=0&qty_seasonal=0",
                headers=APP,
            )
        self.assertEqual(resp.status_code, 200)
        pages = _pages(resp.data)
        self.assertEqual(len(pages), 1)
        _assert_thermal_page(self, pages[0])
        text = _text(pages[0])
        self.assertIn("MARKET PAT", text)
        self.assertIn("SCC-MKT-1", text)
        self.assertIn("MARKET", text)
        self.assertIn("Triangle Farmers Market", text)
        self.assertIn("SUN, DEC 6, 2026", text)
        self.assertIn("Brown Butter Chocolate Chip", text)
        self.assertNotIn("PICKUP", text)
        self.assertNotIn("extra napkins", text)
        self.assertNotRegex(text, r"\d+ of \d+")

    def test_default_url_is_regular_one_count_without_weight(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        text = _text(_pages(resp.data)[0])
        self.assertIn("Regular, 1 ct", text)
        self.assertIn("Brown Butter Chocolate Chip Cookies", text)
        self.assertNotIn("Net Wt", text)
        self.assertNotIn("Mini", text)

    def test_mini_url_defaults_count_and_prints_weight(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_macadamia=1&size=mini",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        text = _text(_pages(resp.data)[0])
        self.assertIn("Macadamia White Chocolate Mini Cookies", text)
        self.assertIn("Mini, 8 ct", text)
        self.assertNotIn("Net Wt", text)
        self.assertIn("Tree nuts (Macadamia, Almonds)", text)
        self.assertIn(DISCLOSURE, text)

    def test_inline_print_keeps_each_size_without_weight(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_peanut_butter=1&size=mini&count=8&inline=1",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        disposition = resp.headers["Content-Disposition"]
        self.assertIn("inline", disposition.lower())
        self.assertNotIn("attachment", disposition.lower())
        text = _text(_pages(resp.data)[0])
        self.assertIn("Mini, 8 ct", text)
        self.assertIn("White Miso Peanut Butter Mini Cookies", text)
        self.assertIn("Tree nuts (Almonds)", text)
        self.assertNotIn("Net Wt", text)
        regular = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1&size=regular&inline=1",
            headers=APP,
        )
        regular_text = _text(_pages(regular.data)[0])
        self.assertIn("Regular, 1 ct", regular_text)
        self.assertNotIn("Net Wt", regular_text)

    def test_nothing_to_print_redirects(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=0",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/admin/print/labels", resp.headers["Location"])

    def test_inline_download_is_still_thermal_4x2(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=2&inline=1",
            headers=APP,
        )
        self.assertEqual(resp.status_code, 200)
        disposition = resp.headers["Content-Disposition"]
        self.assertIn("inline", disposition.lower())
        self.assertNotIn("attachment", disposition.lower())
        self.assertIn("labels-4x2.pdf", disposition)
        pages = _pages(resp.data)
        self.assertEqual(len(pages), 2)
        for page in pages:
            _assert_thermal_page(self, page)

    def test_default_download_stays_an_attachment(self):
        resp = self.client.get(
            f"/admin/print/labels.pdf?batch={BATCH}&qty_chocolate_chip=1",
            headers=APP,
        )
        disposition = resp.headers["Content-Disposition"]
        self.assertIn("attachment", disposition)
        self.assertIn("labels-4x2.pdf", disposition)
        pages = _pages(resp.data)
        self.assertGreaterEqual(len(pages), 1)
        _assert_thermal_page(self, pages[0])

    def test_form_offers_direct_print_without_changing_the_pdf(self):
        html = self.client.get(
            f"/admin/print/labels?batch={BATCH}",
            headers=APP,
        ).get_data(as_text=True)
        self.assertIn('id="regular-print"', html)
        self.assertIn('id="mini-print"', html)
        self.assertIn(">Print</button>", html)
        self.assertIn(">Preview</button>", html)
        self.assertIn('id="printer-bar" hidden', html)
        self.assertIn("Test print", html)
        self.assertIn(">Change</button>", html)
        self.assertIn("/static/js/admin-print.js", html)
        self.assertIn('inline: "1"', html)
        self.assertIn("testWidthMm: 50.8", html)
        self.assertNotIn("Avery", html)
        self.assertNotIn('name="format"', html)


if __name__ == "__main__":
    unittest.main()
