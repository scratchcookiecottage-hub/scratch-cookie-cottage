"""Sunday delivery only (Dec 20, 2026).

There are no more farmers markets for the rest of 2026. The only way to order is
local delivery on a Sunday, on rolling Sundays with no fixed end date. Market
pickup, cottage pickup and Saturday delivery are gone. Orders for a Sunday close
Wednesday 11:59 PM Central. Delivery uses the fee, $20 minimum and ZIP list from
before market-pickup-only ordering; 78751 is on that list.

"Today" is frozen with freezegun so the tests do not depend on the real date.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytz
from freezegun import freeze_time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402

TZ = pytz.timezone("America/Chicago")

# Frozen instants (UTC strings; Chicago is UTC-6 in winter).
SUN_DEC_20_EVENING = "2026-12-21 03:00:00"  # Sun Dec 20, 9:00 PM Central
WED_DEC_23_2358 = "2026-12-24 05:58:00"  # Wed Dec 23, 11:58 PM Central
THU_DEC_24_0001 = "2026-12-24 06:01:00"  # Thu Dec 24, 12:01 AM Central
THU_DEC_24_NOON = "2026-12-24 18:00:00"
MON_JAN_11_2027 = "2027-01-11 18:00:00"
WED_DEC_09_NOON = "2026-12-09 18:00:00"

DELIVERY_ZIPS = [
    "78701", "78702", "78703", "78704", "78705", "78722", "78730", "78731",
    "78733", "78735", "78745", "78746", "78749", "78751", "78756", "78757",
]


def visible_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html_lib.unescape(text))


def local(y, m, d, hh=12, mm=0, ss=0):
    return TZ.localize(datetime(y, m, d, hh, mm, ss))


class ConfigTest(unittest.TestCase):
    def test_cutoff_is_wednesday_1159_pm(self):
        self.assertEqual(Config.CUTOFF_WEEKDAY, 2)
        self.assertEqual((Config.CUTOFF_HOUR, Config.CUTOFF_MINUTE), (23, 59))

    def test_delivery_settings_restored(self):
        self.assertEqual(Config.DELIVERY_MIN_CENTS, 2000)
        self.assertEqual(Config.DELIVERY_FEE_CENTS, 0)
        self.assertEqual(sorted(Config.DELIVERY_ZIPS), DELIVERY_ZIPS)
        self.assertIn("78751", Config.DELIVERY_ZIPS)
        self.assertTrue(Config.delivery_zip_ok("78751"))
        self.assertTrue(Config.delivery_zip_ok("78751-1234"))
        self.assertFalse(Config.delivery_zip_ok("78759"))
        self.assertFalse(Config.delivery_zip_ok(""))

    def test_delivery_map_files_exist_and_include_78751(self):
        static = ROOT / "static"
        self.assertTrue((static / "js" / "delivery-map.js").is_file())
        self.assertTrue((ROOT / "templates" / "_delivery_area.html").is_file())
        geo = json.loads((static / "data" / "delivery-zips.geojson").read_text())
        self.assertEqual(geo["type"], "FeatureCollection")
        zips = sorted(f["properties"]["ZIPCODE"] for f in geo["features"])
        self.assertEqual(zips, DELIVERY_ZIPS)
        feat = next(f for f in geo["features"] if f["properties"]["ZIPCODE"] == "78751")
        self.assertIn(feat["geometry"]["type"], ("Polygon", "MultiPolygon"))
        rings = (
            feat["geometry"]["coordinates"]
            if feat["geometry"]["type"] == "Polygon"
            else [r for poly in feat["geometry"]["coordinates"] for r in poly]
        )
        pts = [p for ring in rings for p in ring]
        for ring in rings:
            self.assertEqual(ring[0], ring[-1], "ring must be closed")
            self.assertGreaterEqual(len(ring), 4)
        lon = sum(p[0] for p in pts) / len(pts)
        lat = sum(p[1] for p in pts) / len(pts)
        self.assertAlmostEqual(lat, 30.31, delta=0.03)
        self.assertAlmostEqual(lon, -97.72, delta=0.03)


class CutoffScheduleTest(unittest.TestCase):
    def test_sun_dec_20_gets_dec_27(self):
        from order_window import next_open_delivery_date

        self.assertEqual(next_open_delivery_date(local(2026, 12, 20, 21)).isoformat(), "2026-12-27")

    def test_wed_dec_23_1158pm_still_gets_dec_27(self):
        from order_window import next_open_delivery_date

        self.assertEqual(
            next_open_delivery_date(local(2026, 12, 23, 23, 58)).isoformat(), "2026-12-27"
        )
        self.assertEqual(
            next_open_delivery_date(local(2026, 12, 23, 23, 59, 59)).isoformat(), "2026-12-27"
        )

    def test_thu_dec_24_gets_jan_3(self):
        from order_window import next_open_delivery_date

        self.assertEqual(next_open_delivery_date(local(2026, 12, 24, 0, 1)).isoformat(), "2027-01-03")
        self.assertEqual(next_open_delivery_date(local(2026, 12, 27, 12)).isoformat(), "2027-01-03")

    def test_ordering_stays_open_after_dec_20(self):
        from order_window import is_order_window_open, next_open_delivery_date

        for at in (local(2026, 12, 21), local(2027, 1, 11), local(2027, 6, 1)):
            self.assertTrue(is_order_window_open(at))
            self.assertEqual(next_open_delivery_date(at).weekday(), 6)

    def test_only_sundays_pass(self):
        from order_window import is_pickup_date_available

        at = local(2026, 12, 20, 21)
        self.assertTrue(is_pickup_date_available(date(2026, 12, 27), at)[0])
        self.assertTrue(is_pickup_date_available(date(2027, 1, 3), at)[0])
        for d in (date(2026, 12, 26), date(2026, 12, 28), date(2027, 1, 2)):
            ok, reason = is_pickup_date_available(d, at)
            self.assertFalse(ok, d)
            self.assertIn("Sundays only", reason)
        self.assertFalse(is_pickup_date_available(date(2026, 12, 20), at)[0])
        self.assertFalse(is_pickup_date_available(date(2026, 12, 13), at)[0])

    def test_fulfillment_options(self):
        from order_window import fulfillment_options

        self.assertEqual(fulfillment_options(date(2026, 12, 27)), ("delivery",))
        self.assertEqual(fulfillment_options(date(2026, 12, 20)), ("delivery",))
        self.assertEqual(fulfillment_options(date(2026, 12, 26)), ())

    def test_slots_are_sundays_with_delivery_ok(self):
        from order_window import list_pickup_slots

        slots = list_pickup_slots(at=local(2026, 12, 20, 21))
        self.assertTrue(slots)
        self.assertTrue(all(s["weekday"] == "sunday" for s in slots))
        self.assertTrue(all(s["delivery_ok"] is True and s["market"] is False for s in slots))
        by_date = {s["date"]: s for s in slots}
        self.assertFalse(by_date["2026-12-20"]["available"])
        self.assertTrue(by_date["2026-12-27"]["available"])
        self.assertIn("2027-01-03", by_date)

    def test_batch_week_is_the_monday_of_the_delivery_sunday(self):
        from order_window import batch_week_from_pickup_date, current_batch_week

        self.assertEqual(batch_week_from_pickup_date("2026-12-27"), "2026-12-21")
        self.assertEqual(current_batch_week(local(2026, 12, 20, 21)), "2026-12-21")
        self.assertEqual(current_batch_week(local(2026, 12, 24, 12)), "2026-12-28")


class PagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def get(self, path: str) -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    @freeze_time(SUN_DEC_20_EVENING)
    def test_order_page_shows_sunday_delivery_only(self):
        html = self.get("/order")
        text = visible_text(html)
        self.assertIn('name="fulfillment" value="delivery"', html)
        self.assertNotIn('value="market"', html)
        self.assertNotIn('value="pickup"', html)
        self.assertIn('name="delivery_zip"', html)
        self.assertIn('name="address"', html)
        self.assertIn("78751", text)
        self.assertIn('data-delivery-geo=', html)
        self.assertIn("delivery-map", html)
        self.assertIn("delivery-map.js", html)
        self.assertIn('value="2026-12-27"', html)
        self.assertNotIn("Market pickup date", html)
        self.assertNotIn("coming soon", text.lower())
        self.assertNotIn("cottage pickup or", text.lower())
        self.assertIn("$20.00", text)
        self.assertIn("Wednesday 11:59 PM", text)
        # Geojson is served.
        resp = self.client.get("/static/data/delivery-zips.geojson")
        self.assertEqual(resp.status_code, 200)

    @freeze_time(SUN_DEC_20_EVENING)
    def test_home_offers_sunday_delivery(self):
        text = visible_text(self.get("/"))
        self.assertIn("Order for Sunday Delivery", text)
        self.assertIn("Sunday, December 27", text)

    @freeze_time(SUN_DEC_20_EVENING)
    def test_api_window_is_open_and_backwards_compatible(self):
        data = json.loads(self.get("/api/window"))
        for key in ("open", "message", "same_week_open", "next_open_date", "cutoff",
                    "timezone", "now", "slots"):
            self.assertIn(key, data)
        self.assertTrue(data["open"])
        self.assertEqual(data["next_open_date"], "2026-12-27")
        self.assertTrue(data["slots"])
        self.assertTrue(all(s["delivery_ok"] is True for s in data["slots"]))

    @freeze_time(MON_JAN_11_2027)
    def test_api_window_still_open_in_january(self):
        data = json.loads(self.get("/api/window"))
        self.assertTrue(data["open"])
        html = self.get("/order")
        self.assertIn('id="order-form"', html)
        self.assertNotIn("coming soon", visible_text(html).lower())

    def test_markets_page_says_no_more_markets(self):
        for frozen in (SUN_DEC_20_EVENING, MON_JAN_11_2027):
            with freeze_time(frozen):
                resp = self.client.get("/markets")
                self.assertEqual(resp.status_code, 200)
                html = resp.get_data(as_text=True)
                text = visible_text(html)
                self.assertIn("no more farmers markets for the rest of 2026", text)
                self.assertIn("Sunday local delivery only", text)
                self.assertIn('href="/order"', html)
                self.assertNotIn("coming soon", text.lower())

    @freeze_time(SUN_DEC_20_EVENING)
    def test_no_stale_market_only_copy_on_customer_pages(self):
        stale = (
            "market pickup only",
            "we do not deliver",
            "pickup only",
            "card only, no sampling",
            "coming soon",
            "order for market pickup",
            "friday",
        )
        for path in ("/", "/order", "/story", "/markets", "/links", "/wholesale", "/blog"):
            text = visible_text(self.get(path)).lower()
            for phrase in stale:
                self.assertNotIn(phrase, text, f"{path}: {phrase}")


class OrderPostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def setUp(self):
        from db import init_db

        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(Config, "DATABASE_PATH", str(Path(self.tmp.name) / "orders.db")),
            # Stripe off: an accepted order reaches only the "card required" error.
            patch.object(Config, "STRIPE_SECRET_KEY", ""),
            patch.object(Config, "STRIPE_PUBLISHABLE_KEY", ""),
        ]
        for p in self.patches:
            p.start()
        init_db()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def csrf(self):
        page = self.client.get("/wholesale").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    def form(self, pickup_date="2026-12-27", fulfillment="delivery", **extra):
        data = {
            "csrf_token": self.csrf(),
            "customer_name": "Pat",
            "customer_email": "pat@example.com",
            "customer_phone": "512-555-0199",
            "pickup_date": pickup_date,
            "delivery_zip": "78751",
            "address": "100 Test St",
            "pack_chocolate_chip": "6",
        }
        if fulfillment is not None:
            data["fulfillment"] = fulfillment
        data.update(extra)
        return data

    def post(self, pickup_date="2026-12-27", fulfillment="delivery", **extra) -> str:
        resp = self.client.post("/order", data=self.form(pickup_date, fulfillment, **extra))
        html = resp.get_data(as_text=True)
        flashes = re.findall(r'<li class="flash [^"]*">(.*?)</li>', html, re.S)
        return " | ".join(html_lib.unescape(f).strip() for f in flashes)

    def assert_accepted(self, flashes: str):
        self.assertEqual(
            flashes, "Card payment is required. Online checkout is temporarily unavailable."
        )

    @freeze_time(SUN_DEC_20_EVENING)
    def test_78751_and_existing_zips_are_accepted(self):
        for zip_code in DELIVERY_ZIPS:
            with self.subTest(zip=zip_code):
                self.assert_accepted(self.post(delivery_zip=zip_code))
        self.assert_accepted(self.post(delivery_zip="78751-4321"))
        self.assert_accepted(self.post(fulfillment=None))

    @freeze_time(SUN_DEC_20_EVENING)
    def test_out_of_zone_zip_is_rejected(self):
        for zip_code in ("78759", "78613", "77002"):
            flashes = self.post(delivery_zip=zip_code)
            self.assertIn("only deliver to ZIP codes", flashes)
        self.assertIn("ZIP code", self.post(delivery_zip=""))

    @freeze_time(SUN_DEC_20_EVENING)
    def test_address_is_required(self):
        self.assertIn("Delivery address is required", self.post(address=""))

    @freeze_time(SUN_DEC_20_EVENING)
    def test_pickup_market_and_cottage_are_rejected(self):
        for value in ("pickup", "market", "cottage", "Pickup"):
            flashes = self.post(fulfillment=value)
            self.assertIn("Sunday local delivery only", flashes, value)

    @freeze_time(SUN_DEC_20_EVENING)
    def test_non_sunday_dates_are_rejected(self):
        for d in ("2026-12-26", "2026-12-28", "2027-01-02", "not-a-date"):
            flashes = self.post(d)
            self.assertNotEqual(
                flashes, "Card payment is required. Online checkout is temporarily unavailable.", d
            )
        self.assertIn("Sundays only", self.post("2026-12-26"))
        self.assertIn("select a Sunday delivery date", self.post(""))

    @freeze_time(SUN_DEC_20_EVENING)
    def test_delivery_minimum_is_enforced(self):
        flashes = self.post(pack_chocolate_chip="0", single_chocolate_chip="4")  # $16
        self.assertIn("at least $20.00", flashes)
        self.assert_accepted(self.post(pack_chocolate_chip="0", single_chocolate_chip="5"))

    @freeze_time(SUN_DEC_20_EVENING)
    def test_sun_dec_20_takes_dec_27(self):
        self.assert_accepted(self.post("2026-12-27"))
        self.assertIn("closed", self.post("2026-12-20"))

    @freeze_time(WED_DEC_23_2358)
    def test_wed_dec_23_1158pm_takes_dec_27(self):
        self.assert_accepted(self.post("2026-12-27"))

    @freeze_time(THU_DEC_24_0001)
    def test_thu_dec_24_rejects_dec_27_takes_jan_3(self):
        self.assertIn("closed", self.post("2026-12-27"))
        self.assert_accepted(self.post("2027-01-03"))


class StoredOrderTest(unittest.TestCase):
    """New orders use the pre-market schema; old orders still render."""

    def setUp(self):
        from app import app
        from db import init_db

        app.config["TESTING"] = True
        self.client = app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(Config, "DATABASE_PATH", str(Path(self.tmp.name) / "orders.db")),
            patch.object(Config, "STRIPE_SECRET_KEY", "sk_test_delivery"),
            patch.object(Config, "STRIPE_PUBLISHABLE_KEY", "pk_test_delivery"),
            patch.object(Config, "DELIVERY_FEE_CENTS", 300),
        ]
        for p in self.patches:
            p.start()
        init_db()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    @freeze_time(SUN_DEC_20_EVENING)
    def test_delivery_order_stored_like_before_and_fee_sent_to_stripe(self):
        from db import get_order_by_number

        captured = {}

        def fake_create(**kwargs):
            captured["create"] = kwargs
            return SimpleNamespace(id="cs_test_deliv", client_secret="sec", status="open",
                                   payment_status="unpaid", metadata=kwargs.get("metadata") or {})

        page = self.client.get("/order").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        with patch("app.stripe.checkout.Session.create", side_effect=fake_create):
            resp = self.client.post("/order", data={
                "csrf_token": token,
                "customer_name": "Pat",
                "customer_email": "pat@example.com",
                "customer_phone": "512-555-0199",
                "fulfillment": "delivery",
                "pickup_date": "2026-12-27",
                "delivery_zip": "78751",
                "address": "100 Test St",
                "pack_chocolate_chip": "6",
            })
        self.assertEqual(resp.status_code, 200)
        number = re.search(r"SCC-\d{6}-[A-F0-9]+", resp.get_data(as_text=True)).group(0)
        stored = get_order_by_number(number)
        self.assertEqual(stored["fulfillment"], "delivery")
        self.assertEqual(stored["pickup_day"], "sunday")
        self.assertEqual(stored["pickup_date"], "2026-12-27")
        self.assertEqual(stored["batch_week"], "2026-12-21")
        self.assertIn("100 Test St", stored["address"])
        self.assertIn("78751", stored["address"])
        self.assertEqual(stored["delivery_fee_cents"], 300)
        self.assertEqual(stored["total_cents"], 2500)
        self.assertNotIn("MARKET PICKUP", stored["notes"] or "")
        names = [i["price_data"]["product_data"]["name"] for i in captured["create"]["line_items"]]
        self.assertIn("Local delivery fee", names)
        fee = [i for i in captured["create"]["line_items"]
               if i["price_data"]["product_data"]["name"] == "Local delivery fee"][0]
        self.assertEqual(fee["price_data"]["unit_amount"], 300)

        from app import _packing_fulfillment
        self.assertEqual(_packing_fulfillment(stored), ("Delivery", ""))

    def test_old_market_cottage_and_delivery_orders_still_render(self):
        from db import create_order

        base = {
            "created_at": "2026-12-01T01:00:00",
            "customer_email": "ada@example.com",
            "customer_phone": "512-555-0100",
            "items": [],
            "subtotal_cents": 2200,
            "total_cents": 2200,
            "payment_method": "stripe",
            "payment_status": "paid",
            "status": "confirmed",
            "batch_week": "2026-12-07",
        }
        orders = [
            dict(order_number="SCC-OLD-DELIV", customer_name="Del Ivery", fulfillment="delivery",
                 pickup_day="sunday", pickup_date="2026-12-13", address="1 Main St\nAustin, TX 78746",
                 notes="", delivery_fee_cents=300, **{**base, "total_cents": 2500}),
            dict(order_number="SCC-OLD-COTT", customer_name="Cot Tage", fulfillment="pickup",
                 pickup_day="saturday", pickup_date="2026-12-12", address="", notes="",
                 delivery_fee_cents=0, **base),
            dict(order_number="SCC-NEW-MKT", customer_name="Mark Et", fulfillment="pickup",
                 pickup_day="sunday", pickup_date="2026-12-13", address="",
                 notes="MARKET PICKUP: Triangle Farmers Market, 10am-2pm", delivery_fee_cents=0, **base),
        ]
        with patch.object(Config, "PUSH_REGISTER_SECRET", "test-gate"):
            for o in orders:
                create_order(o)
            with self.client.session_transaction() as sess:
                sess["admin"] = True
            headers = {"X-SCC-App": "test-gate"}
            for path in ("/admin?batch=2026-12-07", "/admin/print/orders?batch=2026-12-07"):
                self.assertEqual(self.client.get(path, headers=headers).status_code, 200, path)
            dash = self.client.get("/admin?batch=2026-12-07", headers=headers).get_data(as_text=True)
            for name in ("Del Ivery", "Cot Tage", "Mark Et"):
                self.assertIn(name, dash)
            deliv = self.client.get("/order/success/SCC-OLD-DELIV").get_data(as_text=True)
            self.assertIn("Delivery day:", deliv)
            self.assertIn("1 Main St", deliv)
            self.assertNotIn("Pick up at the market", deliv)
            cott = self.client.get("/order/success/SCC-OLD-COTT").get_data(as_text=True)
            self.assertIn("Pickup is at our cottage", cott)
            mkt = self.client.get("/order/success/SCC-NEW-MKT").get_data(as_text=True)
            self.assertIn("Pick up at the market", mkt)

        from app import _packing_fulfillment
        self.assertEqual(
            _packing_fulfillment(
                {"fulfillment": "pickup", "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm"}
            ),
            ("Market", "Triangle Farmers Market"),
        )


if __name__ == "__main__":
    unittest.main()
