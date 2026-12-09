"""Market pickup only (Dec 9, 2026).

The only way to order is pickup at the Triangle Farmers Market (Sundays 10am-2pm,
Triangle Commons Pocket Park, 722 W. 46th St., Austin; pickup only, card only, no
sampling). Cottage pickup and local delivery are gone. The orderable dates are the
Sundays in Config.MARKET_SUNDAY_DATES, closed by the Wednesday 11:59 PM Central
cutoff. After the last listed date ordering is closed ("next market dates coming
soon").

"Today" is frozen with freezegun so the tests do not depend on the real date.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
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

from config import Config, _iso_date_list  # noqa: E402

DEFAULT_DATES = ["2026-12-06", "2026-12-13", "2026-12-20"]
# Frozen instants (UTC strings; Chicago is UTC-6 in winter).
WED_DEC_09_NOON = "2026-12-09 18:00:00"
WED_DEC_09_2358 = "2026-12-10 05:58:00"  # Wed Dec 9, 11:58 PM Central
THU_DEC_10_0001 = "2026-12-10 06:01:00"  # Thu Dec 10, 12:01 AM Central
THU_DEC_10_NOON = "2026-12-10 18:00:00"
WED_DEC_16_2358 = "2026-12-17 05:58:00"  # Wed Dec 16, 11:58 PM Central
THU_DEC_17_NOON = "2026-12-17 18:00:00"  # 12/20 is locked: nothing left to order
TUE_DEC_22 = "2026-12-22 18:00:00"  # every listed date has passed
MON_DEC_07 = "2026-12-07 18:00:00"  # Dec 6 has just passed

TZ = pytz.timezone("America/Chicago")


def visible_text(page: str) -> str:
    page = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html_lib.unescape(text))


# The only "deliver"/"cottage pickup" wording left on customer pages: FAQ answers
# that say "No", which help people who search for delivery.
ALLOWED_PHRASES = (
    "Do you deliver or offer cottage pickup? No. All orders are pickup only at the Triangle Farmers Market.",
    "Yes. Pickup only, card only, no sampling. We do not offer cottage pickup or delivery.",
)


def clean(text: str) -> str:
    for ok in ALLOWED_PHRASES:
        text = text.replace(ok, "")
    return text


def local(y, m, d, hh=12, mm=0, ss=0):
    return TZ.localize(datetime(y, m, d, hh, mm, ss))


class ConfigTest(unittest.TestCase):
    def test_default_dates_are_one_list(self):
        self.assertEqual(Config.MARKET_SUNDAY_DATES, DEFAULT_DATES)

    def test_cutoff_is_wednesday_1159_pm(self):
        self.assertEqual(
            (Config.CUTOFF_WEEKDAY, Config.CUTOFF_HOUR, Config.CUTOFF_MINUTE), (2, 23, 59)
        )
        self.assertEqual(Config.TIMEZONE, "America/Chicago")

    def test_delivery_and_cottage_settings_are_gone(self):
        for name in (
            "DELIVERY_FEE_CENTS",
            "DELIVERY_MIN_CENTS",
            "DELIVERY_ZIPS",
            "SUNDAY_PICKUP_ENABLED",
            "normalize_zip",
            "delivery_zip_ok",
        ):
            self.assertFalse(hasattr(Config, name), name)

    def test_market_facts(self):
        m = Config.SUNDAY_MARKET
        self.assertEqual(m["name"], "Triangle Farmers Market")
        self.assertEqual(m["place"], "Triangle Commons Pocket Park")
        self.assertIn("722 W. 46th St.", m["address"])
        self.assertEqual(m["rules"], ["Pickup only", "Card only", "No sampling"])

    def test_env_var_parsing(self):
        d = DEFAULT_DATES
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MARKET_SUNDAY_DATES", None)
            self.assertEqual(_iso_date_list("MARKET_SUNDAY_DATES", d), d)
        with patch.dict(os.environ, {"MARKET_SUNDAY_DATES": ""}):
            self.assertEqual(_iso_date_list("MARKET_SUNDAY_DATES", d), [])
        with patch.dict(
            os.environ, {"MARKET_SUNDAY_DATES": " 2027-01-10 , 2026-12-06,2026-12-06, nope ,"}
        ):
            self.assertEqual(
                _iso_date_list("MARKET_SUNDAY_DATES", d), ["2026-12-06", "2027-01-10"]
            )

    def test_non_sunday_entries_are_ignored(self):
        from order_window import market_sunday_dates

        # 2026-12-05 is a Saturday, 2026-12-09 a Wednesday.
        with patch.object(
            Config, "MARKET_SUNDAY_DATES", ["2026-12-05", "2026-12-09", "2026-12-13"]
        ):
            self.assertEqual(market_sunday_dates(), [date(2026, 12, 13)])


class CutoffScheduleTest(unittest.TestCase):
    def test_wed_1158pm_gets_dec_13(self):
        from order_window import list_pickup_slots, next_open_market_date, open_market_dates

        at = local(2026, 12, 9, 23, 58)
        self.assertEqual(next_open_market_date(at), date(2026, 12, 13))
        self.assertEqual(open_market_dates(at), [date(2026, 12, 13), date(2026, 12, 20)])
        self.assertEqual(
            [s["date"] for s in list_pickup_slots(at=at) if s["available"]],
            ["2026-12-13", "2026-12-20"],
        )

    def test_thu_dec_10_gets_dec_20(self):
        from order_window import is_pickup_date_available, list_pickup_slots, next_open_market_date

        for at in (local(2026, 12, 10, 0, 1), local(2026, 12, 10, 12)):
            self.assertEqual(next_open_market_date(at), date(2026, 12, 20))
            ok, reason = is_pickup_date_available(date(2026, 12, 13), at)
            self.assertFalse(ok)
            self.assertIn("closed", reason)
            self.assertTrue(is_pickup_date_available(date(2026, 12, 20), at)[0])
            by_date = {s["date"]: s for s in list_pickup_slots(at=at)}
            self.assertFalse(by_date["2026-12-13"]["available"])
            self.assertTrue(by_date["2026-12-20"]["available"])

    def test_cutoff_instant(self):
        from order_window import is_pickup_date_available

        self.assertTrue(is_pickup_date_available(date(2026, 12, 13), local(2026, 12, 9, 23, 59, 59))[0])
        self.assertFalse(is_pickup_date_available(date(2026, 12, 13), local(2026, 12, 10, 0, 0, 0))[0])

    def test_dec_20_closes_wed_dec_16(self):
        from order_window import is_pickup_date_available

        self.assertTrue(is_pickup_date_available(date(2026, 12, 20), local(2026, 12, 16, 23, 58))[0])
        self.assertFalse(is_pickup_date_available(date(2026, 12, 20), local(2026, 12, 17, 0, 1))[0])

    def test_batch_week_is_the_monday_of_the_market_sunday(self):
        from order_window import batch_week_from_pickup_date, current_batch_week

        self.assertEqual(batch_week_from_pickup_date(date(2026, 12, 13)), "2026-12-07")
        self.assertEqual(current_batch_week(local(2026, 12, 9, 23, 58)), "2026-12-07")
        self.assertEqual(current_batch_week(local(2026, 12, 10)), "2026-12-14")

    def test_only_listed_sundays_pass(self):
        from order_window import is_pickup_date_available

        at = local(2026, 12, 9)
        self.assertTrue(is_pickup_date_available(date(2026, 12, 13), at)[0])
        for d in (
            date(2026, 12, 12),  # Saturday
            date(2026, 12, 11),  # Friday
            date(2026, 12, 14),  # Monday
            date(2026, 12, 27),  # a Sunday that is not listed
            date(2027, 1, 3),
        ):
            ok, reason = is_pickup_date_available(d, at)
            self.assertFalse(ok, d)
            self.assertIn("Triangle Farmers Market", reason)

    def test_past_market_date_is_not_available_or_offered(self):
        from order_window import is_pickup_date_available, list_pickup_slots

        at = local(2026, 12, 8)
        ok, reason = is_pickup_date_available(date(2026, 12, 6), at)
        self.assertFalse(ok)
        self.assertIn("passed", reason)
        self.assertNotIn("2026-12-06", [s["date"] for s in list_pickup_slots(at=at)])

    def test_after_the_last_date_ordering_is_closed(self):
        from order_window import (
            is_order_window_open,
            list_pickup_slots,
            market_active,
            next_open_market_date,
            same_week_status,
            window_status,
        )

        # Thu Dec 17: Dec 20 is locked and no later date is listed.
        for at in (local(2026, 12, 17, 12), local(2026, 12, 22, 12), local(2027, 3, 1)):
            self.assertIsNone(next_open_market_date(at))
            self.assertFalse(is_order_window_open(at))
            self.assertFalse(any(s["available"] for s in list_pickup_slots(at=at)))
            status = same_week_status(at)
            self.assertFalse(status["same_week_open"])
            self.assertTrue(status["market_dates_coming_soon"])
            self.assertEqual(status["next_open_date"], "")
            self.assertIn("Next market dates are coming soon", status["message"])
            self.assertEqual(window_status(at), (False, status["message"]))
        self.assertFalse(market_active(local(2026, 12, 22, 12)))

    def test_extending_the_list_reopens_ordering(self):
        from order_window import next_open_market_date

        at = local(2026, 12, 22, 12)
        self.assertIsNone(next_open_market_date(at))
        with patch.object(Config, "MARKET_SUNDAY_DATES", DEFAULT_DATES + ["2026-12-27"]):
            self.assertEqual(next_open_market_date(at), date(2026, 12, 27))

    def test_labels(self):
        from order_window import market_dates_label

        self.assertEqual(market_dates_label(local(2026, 12, 1)), "Sundays Dec 6, 13, and 20")
        self.assertEqual(market_dates_label(local(2026, 12, 9)), "Sundays Dec 13 and 20")
        self.assertEqual(market_dates_label(local(2026, 12, 15)), "Sunday Dec 20")
        self.assertEqual(market_dates_label(local(2026, 12, 22)), "")

    def test_fulfillment_options(self):
        from order_window import fulfillment_options

        self.assertEqual(fulfillment_options(date(2026, 12, 13)), ("market",))
        self.assertEqual(fulfillment_options(date(2026, 12, 12)), ())


class OrderPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def get(self, path: str) -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    @freeze_time(WED_DEC_09_NOON)
    def test_order_page_shows_only_market_pickup(self):
        html = self.get("/order")
        text = visible_text(html)
        self.assertIn('name="fulfillment" value="market"', html)
        self.assertEqual(html.count('name="fulfillment"'), 1)
        self.assertNotIn('value="delivery"', html)
        self.assertNotIn('value="pickup"', html)
        for gone in (
            'name="delivery_zip"',
            'name="address"',
            "delivery-fields",
            "delivery-map",
            "leaflet",
            "data-delivery",
            "data-allowed-zips",
        ):
            self.assertNotIn(gone, html, gone)
        for phrase in (
            "Pickup only",
            "Card only",
            "No sampling",
            "Triangle Farmers Market",
            "Triangle Commons Pocket Park",
            "722 W. 46th St.",
            "10am-2pm",
            "Wednesday 11:59 PM",
        ):
            self.assertIn(phrase, text, phrase)
        self.assertNotRegex(clean(text).lower(), r"deliver|cottage pickup|pickup at our cottage")
        self.assertNotRegex(text, r"Saturday")

    @freeze_time(WED_DEC_09_NOON)
    def test_wednesday_dates_offered(self):
        html = self.get("/order")
        radios = re.findall(r'<input type="radio" name="pickup_date" value="([^"]+)"([^>]*)>', html, re.S)
        self.assertEqual([r[0] for r in radios], ["2026-12-13", "2026-12-20"])
        self.assertTrue(all("disabled" not in r[1] for r in radios))
        # First open date is preselected.
        self.assertIn("checked", radios[0][1])
        self.assertNotIn("2026-12-06", html)

    @freeze_time(THU_DEC_10_NOON)
    def test_thursday_locks_dec_13(self):
        html = self.get("/order")
        radios = {
            m.group(1): m.group(2)
            for m in re.finditer(
                r'<input type="radio" name="pickup_date" value="([^"]+)"([^>]*)>', html, re.S
            )
        }
        self.assertEqual(list(radios), ["2026-12-13", "2026-12-20"])
        self.assertIn("disabled", radios["2026-12-13"])
        self.assertNotIn("checked", radios["2026-12-13"])
        self.assertNotIn("disabled", radios["2026-12-20"])
        self.assertIn("checked", radios["2026-12-20"])
        self.assertIn("orders closed", visible_text(html))

    @freeze_time(TUE_DEC_22)
    def test_closed_state_after_the_last_date(self):
        html = self.get("/order")
        text = visible_text(html)
        self.assertIn("Next market dates are coming soon", text)
        self.assertIn("not taking orders", text)
        self.assertNotIn('id="order-form"', html)
        self.assertNotIn('name="pickup_date"', html)
        self.assertNotRegex(clean(text).lower(), r"deliver|cottage pickup")
        # The rest of the site keeps working.
        for path in ("/", "/story", "/markets", "/links", "/blog", "/wholesale", "/merch"):
            self.get(path)
        self.assertNotIn("/markets</loc>", self.get("/sitemap.xml"))

    @freeze_time(THU_DEC_17_NOON)
    def test_closed_state_when_last_date_is_locked(self):
        html = self.get("/order")
        self.assertIn("Next market dates are coming soon", visible_text(html))
        self.assertNotIn('id="order-form"', html)

    @freeze_time(WED_DEC_09_NOON)
    def test_api_window_shape_is_unchanged(self):
        data = json.loads(self.get("/api/window"))
        for key in ("open", "message", "same_week_open", "cutoff", "timezone", "now", "slots"):
            self.assertIn(key, data)
        self.assertTrue(data["open"])
        self.assertTrue(data["same_week_open"])
        self.assertEqual(data["cutoff"], "Wednesday 11:59 PM")
        self.assertEqual(data["next_open_date"], "2026-12-13")
        slot = data["slots"][0]
        for key in (
            "date", "weekday", "label", "available", "reason", "batch_week",
            "is_same_week", "market", "delivery_ok",
        ):
            self.assertIn(key, slot)
        self.assertEqual(
            [(s["date"], s["market"], s["delivery_ok"]) for s in data["slots"]],
            [("2026-12-13", True, False), ("2026-12-20", True, False)],
        )

    @freeze_time(TUE_DEC_22)
    def test_api_window_closed(self):
        data = json.loads(self.get("/api/window"))
        self.assertFalse(data["open"])
        self.assertEqual(data["slots"], [])
        self.assertEqual(data["next_open_date"], "")


class SiteCopyTest(unittest.TestCase):
    """No cottage pickup or delivery copy on the customer-facing pages."""

    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    # /blog (index and posts) is deliberately not scanned: blog copy is out of scope
    # for this change and still mentions delivery (flagged for a follow-up).
    PAGES = ("/", "/order", "/story", "/markets", "/links", "/wholesale", "/merch")
    BANNED = re.compile(
        r"deliver|cottage pickup|pickup is at our cottage|pickup at our cottage|"
        r"delivery zip|local delivery|saturday pickup|saturday or sunday",
        re.I,
    )

    def page(self, path):
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    @freeze_time(WED_DEC_09_NOON)
    def test_no_delivery_or_cottage_pickup_copy(self):
        for path in self.PAGES:
            html = self.page(path)
            text = visible_text(html)
            text = clean(text)
            self.assertIsNone(self.BANNED.search(text), (path, self.BANNED.search(text)))
            for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
                blob = json.dumps(json.loads(block))
                blob = blob.replace("Do you deliver or offer cottage pickup?", "").replace(
                    "We do not offer cottage pickup or delivery.", ""
                )
                blob = blob.replace("No. All orders are pickup only", "")
                self.assertIsNone(self.BANNED.search(blob), (path, "json-ld"))
            head = re.sub(r"<script\b.*?</script>", "", html.split("</head>")[0], flags=re.S)
            self.assertIsNone(self.BANNED.search(head), (path, "head"))

    @freeze_time(WED_DEC_09_NOON)
    def test_market_facts_on_key_pages(self):
        for path in ("/", "/order", "/story", "/markets", "/links"):
            text = visible_text(self.page(path))
            self.assertIn("Triangle Farmers Market", text, path)
            self.assertIn("722 W. 46th St.", text, path)
            self.assertIn("10am", text, path)
        for path in ("/", "/order", "/story", "/markets"):
            text = visible_text(self.page(path))
            self.assertIn("Pickup only", text, path)
            self.assertIn("card only", text.lower(), path)
            self.assertIn("No sampling", text.replace("no sampling", "No sampling"), path)

    @freeze_time(WED_DEC_09_NOON)
    def test_home_and_footer_name_dates_and_cutoff(self):
        text = visible_text(self.page("/"))
        self.assertIn("Sundays Dec 13 and 20", text)
        self.assertIn("Wednesday 11:59 PM", text)

    @freeze_time(TUE_DEC_22)
    def test_pages_say_dates_coming_soon_after_last_date(self):
        for path in ("/", "/story", "/markets", "/links"):
            text = visible_text(self.page(path))
            self.assertIn("coming soon", text.lower(), path)
            self.assertNotRegex(clean(text).lower(), r"deliver|cottage pickup", path)

    @freeze_time(WED_DEC_09_NOON)
    def test_faq_json_ld_on_order_page(self):
        html = self.page("/order")
        blocks = [
            json.loads(b)
            for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        ]
        faq = next(b for b in blocks if b.get("@type") == "FAQPage")
        answers = " ".join(q["acceptedAnswer"]["text"] for q in faq["mainEntity"])
        self.assertIn("Triangle Farmers Market", answers)
        self.assertIn("Pickup only", answers)
        self.assertIn("11:59 PM Central", answers)

    def test_seo_overrides_have_no_delivery_claims(self):
        import seo_overrides as so

        blobs = []
        for post in so.POST_SEO.values():
            blobs += [post.get("title", ""), post.get("description", "")]
        blobs += list(so.POST_ANSWER.values())
        for qa in so.POST_FAQ.values():
            for q, a in qa:
                blobs += [q, a]
        for blob in blobs:
            self.assertNotRegex(blob, r"(?i)local delivery|cottage pickup|we deliver|can you deliver", blob)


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
        # /wholesale always has a form (the order form is hidden once dates run out).
        page = self.client.get("/wholesale").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    def form(self, pickup_date, fulfillment="market", **extra):
        data = {
            "csrf_token": self.csrf(),
            "customer_name": "Pat",
            "customer_email": "pat@example.com",
            "customer_phone": "512-555-0199",
            "pickup_date": pickup_date,
            "pack_chocolate_chip": "6",
        }
        if fulfillment is not None:
            data["fulfillment"] = fulfillment
        data.update(extra)
        return data

    def post(self, pickup_date, fulfillment="market", **extra) -> str:
        resp = self.client.post("/order", data=self.form(pickup_date, fulfillment, **extra))
        html = resp.get_data(as_text=True)
        flashes = re.findall(r'<li class="flash [^"]*">(.*?)</li>', html, re.S)
        return " | ".join(html_lib.unescape(f).strip() for f in flashes)

    def assert_accepted(self, flashes: str):
        # Only the Stripe-off error remains: nothing about the date or fulfillment.
        self.assertEqual(
            flashes, "Card payment is required. Online checkout is temporarily unavailable."
        )

    def order_count(self) -> int:
        from db import list_orders

        return len(list_orders(paid_only=False))

    @freeze_time(WED_DEC_09_NOON)
    def test_market_date_is_accepted(self):
        self.assert_accepted(self.post("2026-12-13"))
        self.assert_accepted(self.post("2026-12-20"))
        # A missing fulfillment field means market pickup.
        self.assert_accepted(self.post("2026-12-13", fulfillment=None))

    @freeze_time(WED_DEC_09_NOON)
    def test_server_rejects_delivery_and_cottage_values(self):
        for value in ("delivery", "pickup", "cottage", "cottage_pickup", "local_delivery", "Delivery ", "x"):
            with self.subTest(value=value):
                msg = self.post(
                    "2026-12-13",
                    fulfillment=value,
                    delivery_zip="78746",
                    address="1 Main St, Austin, TX 78746",
                )
                self.assertIn("no longer available", msg)
                self.assertIn("pickup only at the Triangle Farmers Market", msg)
        self.assertEqual(self.order_count(), 0)

    @freeze_time(WED_DEC_09_NOON)
    def test_server_rejects_non_market_dates(self):
        cases = {
            "2026-12-12": "only take orders for pickup at the Triangle Farmers Market",  # Saturday
            "2026-12-11": "only take orders for pickup at the Triangle Farmers Market",  # Friday
            "2026-12-27": "only take orders for pickup at the Triangle Farmers Market",  # unlisted Sunday
            "2026-12-06": "already passed",  # listed but past
            "not-a-date": "Invalid pickup date",
            "": "Please select a market pickup date",
        }
        for iso, expect in cases.items():
            with self.subTest(date=iso):
                self.assertIn(expect, self.post(iso))
        self.assertEqual(self.order_count(), 0)

    @freeze_time(WED_DEC_09_2358)
    def test_wed_1158pm_still_takes_dec_13(self):
        self.assert_accepted(self.post("2026-12-13"))

    @freeze_time(THU_DEC_10_0001)
    def test_thursday_rejects_dec_13_but_takes_dec_20(self):
        msg = self.post("2026-12-13")
        self.assertIn("closed Wednesday 11:59 PM", msg)
        self.assertIn("later market date", msg)
        self.assert_accepted(self.post("2026-12-20"))
        self.assertEqual(self.order_count(), 0)

    @freeze_time(TUE_DEC_22)
    def test_after_last_date_server_takes_no_orders(self):
        self.assertIn("already passed", self.post("2026-12-20"))
        self.assertIn("only take orders for pickup", self.post("2026-12-27"))
        self.assertIn("coming soon", self.post(""))
        self.assertEqual(self.order_count(), 0)

    @freeze_time(THU_DEC_17_NOON)
    def test_last_date_locked_server_takes_no_orders(self):
        self.assertIn("closed Wednesday 11:59 PM", self.post("2026-12-20"))
        self.assertEqual(self.order_count(), 0)

    @freeze_time(TUE_DEC_22)
    def test_extended_list_takes_new_date(self):
        with patch.object(Config, "MARKET_SUNDAY_DATES", DEFAULT_DATES + ["2027-01-10"]):
            self.assert_accepted(self.post("2027-01-10"))
            self.assertIn("only take orders", self.post("2027-01-17"))

    @freeze_time(WED_DEC_09_NOON)
    def test_market_order_is_stored_as_pickup_with_a_note(self):
        from db import list_orders

        captured = {}

        def fake_create(**kwargs):
            captured["create"] = kwargs
            return SimpleNamespace(
                id="cs_test_market",
                client_secret="cs_test_secret",
                status="open",
                payment_status="unpaid",
                metadata=kwargs.get("metadata") or {},
            )

        with patch.object(Config, "STRIPE_SECRET_KEY", "sk_test"), patch.object(
            Config, "STRIPE_PUBLISHABLE_KEY", "pk_test"
        ), patch("app.stripe.checkout.Session.create", side_effect=fake_create):
            resp = self.client.post(
                "/order",
                data=self.form(
                    "2026-12-13",
                    notes="extra napkins",
                    # Stale delivery fields from an old page are ignored, not stored.
                    address="1 Main St",
                    delivery_zip="78746",
                ),
            )
        self.assertEqual(resp.status_code, 200)
        orders = list_orders(paid_only=False)
        self.assertEqual(len(orders), 1)
        o = orders[0]
        self.assertEqual(o["fulfillment"], "pickup")
        self.assertEqual(o["pickup_day"], "sunday")
        self.assertEqual(o["pickup_date"], "2026-12-13")
        self.assertEqual(o["batch_week"], "2026-12-07")
        self.assertEqual(o["address"], "")
        self.assertEqual(o["delivery_fee_cents"], 0)
        self.assertEqual(o["total_cents"], 2200)
        self.assertIn("MARKET PICKUP: Triangle Farmers Market, 10am-2pm", o["notes"])
        self.assertIn("extra napkins", o["notes"])
        self.assertEqual(captured["create"]["metadata"]["pickup_day"], "sunday")
        self.assertEqual(captured["create"]["metadata"]["pickup_date"], "2026-12-13")
        names = [i["price_data"]["product_data"]["name"] for i in captured["create"]["line_items"]]
        self.assertFalse(any("deliver" in n.lower() for n in names))


class LegacyOrdersStillWorkTest(unittest.TestCase):
    """Orders stored before market-only ordering must keep rendering."""

    def test_admin_and_success_pages_read_old_values(self):
        from app import app
        from db import create_order, init_db

        app.config["TESTING"] = True
        client = app.test_client()
        tmp = tempfile.TemporaryDirectory()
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
                 pickup_day="saturday", pickup_date="2026-12-12", address="1 Main St\nAustin, TX 78746",
                 notes="", delivery_fee_cents=300, **{**base, "total_cents": 2500}),
            dict(order_number="SCC-OLD-COTT", customer_name="Cot Tage", fulfillment="pickup",
                 pickup_day="saturday", pickup_date="2026-12-12", address="", notes="",
                 delivery_fee_cents=0, **base),
            dict(order_number="SCC-NEW-MKT", customer_name="Mark Et", fulfillment="pickup",
                 pickup_day="sunday", pickup_date="2026-12-13", address="",
                 notes="MARKET PICKUP: Triangle Farmers Market, 10am-2pm", delivery_fee_cents=0, **base),
        ]
        with patch.object(Config, "DATABASE_PATH", str(Path(tmp.name) / "orders.db")), patch.object(
            Config, "PUSH_REGISTER_SECRET", "test-gate"
        ), freeze_time(WED_DEC_09_NOON):
            init_db()
            for o in orders:
                create_order(o)
            with client.session_transaction() as sess:
                sess["admin"] = True
            headers = {"X-SCC-App": "test-gate"}
            for path in (
                "/admin?batch=2026-12-07",
                "/admin/print/orders?batch=2026-12-07",
                "/admin/print/counts?batch=2026-12-07",
            ):
                resp = client.get(path, headers=headers)
                self.assertEqual(resp.status_code, 200, path)
            dash = client.get("/admin?batch=2026-12-07", headers=headers).get_data(as_text=True)
            self.assertIn("Del Ivery", dash)
            self.assertIn("Cot Tage", dash)
            self.assertIn("Mark Et", dash)
            self.assertIn("Delivery", dash)  # stored value stays readable

            deliv = client.get("/order/success/SCC-OLD-DELIV").get_data(as_text=True)
            self.assertIn("Delivery day:", deliv)
            self.assertIn("1 Main St", deliv)
            cott = client.get("/order/success/SCC-OLD-COTT").get_data(as_text=True)
            self.assertIn("Pickup is at our cottage", cott)
            mkt = client.get("/order/success/SCC-NEW-MKT").get_data(as_text=True)
            self.assertIn("Pick up at the market", mkt)
            self.assertIn("Triangle Commons Pocket Park", mkt)
            self.assertIn("Pickup only, card only, no sampling", mkt)
            self.assertNotIn("Pickup is at our cottage", mkt)
        tmp.cleanup()

    def test_packing_label_helper_keeps_old_values(self):
        from app import _packing_fulfillment

        self.assertEqual(_packing_fulfillment({"fulfillment": "delivery"}), ("Delivery", ""))
        self.assertEqual(_packing_fulfillment({"fulfillment": "pickup", "notes": ""}), ("Pickup", ""))
        self.assertEqual(
            _packing_fulfillment(
                {"fulfillment": "pickup", "notes": "MARKET PICKUP: Triangle Farmers Market, 10am-2pm"}
            ),
            ("Market", "Triangle Farmers Market"),
        )


class EnvOverrideSubprocessTest(unittest.TestCase):
    """MARKET_SUNDAY_DATES in a fresh interpreter."""

    SCRIPT = textwrap.dedent(
        """
        from freezegun import freeze_time
        with freeze_time("2026-12-09 18:00:00"):
            from app import app
            from order_window import list_pickup_slots
            c = app.test_client()
            order = c.get("/order").get_data(as_text=True)
            slots = [s["date"] for s in list_pickup_slots()]
            print("SLOTS=" + ",".join(slots))
            print("FORM=" + str('id="order-form"' in order))
            print("SOON=" + str("Next market dates are coming soon" in order))
        """
    )

    def run_with(self, **env_overrides):
        env = {k: v for k, v in os.environ.items() if k != "MARKET_SUNDAY_DATES"}
        env.update(env_overrides)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        out = subprocess.run(
            [sys.executable, "-c", self.SCRIPT],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        return dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)

    def test_unset_uses_defaults(self):
        r = self.run_with()
        self.assertEqual(r["SLOTS"], "2026-12-13,2026-12-20")
        self.assertEqual(r["FORM"], "True")
        self.assertEqual(r["SOON"], "False")

    def test_empty_env_means_ordering_closed(self):
        r = self.run_with(MARKET_SUNDAY_DATES="")
        self.assertEqual(r["SLOTS"], "")
        self.assertEqual(r["FORM"], "False")
        self.assertEqual(r["SOON"], "True")

    def test_env_var_overrides_dates(self):
        r = self.run_with(MARKET_SUNDAY_DATES="2026-12-13,2027-01-10")
        self.assertEqual(r["SLOTS"], "2026-12-13,2027-01-10")

    def test_old_pause_and_delivery_env_vars_are_ignored(self):
        r = self.run_with(SUNDAY_PICKUP_ENABLED="false", DELIVERY_FEE_CENTS="500")
        self.assertEqual(r["SLOTS"], "2026-12-13,2026-12-20")


if __name__ == "__main__":
    unittest.main()
