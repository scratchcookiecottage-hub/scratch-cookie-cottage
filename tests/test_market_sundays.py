"""Sundays: regular Sundays are cottage pickup or local delivery (like Saturday);
the Sundays in Config.MARKET_SUNDAY_DATES (2026-12-06, 12-13, 12-20 by default) are
market pickup only at the Triangle Farmers Market: no cottage pickup, no delivery.

"Today" is frozen with freezegun so the tests do not depend on the real date.
"""

from __future__ import annotations

import html as html_lib
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from freezegun import freeze_time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config, _iso_date_list  # noqa: E402

DEFAULT_DATES = ["2026-12-06", "2026-12-13", "2026-12-20"]
# Frozen instants (UTC strings; Chicago is UTC-6 in winter).
THU_NOV_19 = "2026-11-19 18:00:00"  # Thu noon CST, after the Nov 22 weekend cutoff
TUE_DEC_01 = "2026-12-01 18:00:00"  # Tue noon CST
WED_DEC_02_LATE = "2026-12-03 05:30:00"  # Wed 11:30 PM CST (before cutoff)
THU_DEC_03_EARLY = "2026-12-03 06:30:00"  # Thu 12:30 AM CST (after cutoff)
TUE_DEC_08 = "2026-12-08 18:00:00"  # Dec 6 has passed
TUE_DEC_22 = "2026-12-22 18:00:00"  # all market dates have passed
MON_NOV_16 = "2026-11-16 18:00:00"  # Nov 22 still open

REGULAR_SUNDAYS = ["2026-11-22", "2026-11-29", "2026-12-27", "2027-01-03"]


def visible_text(page: str) -> str:
    text = re.sub(r"<[^>]+>", "", page)
    return re.sub(r"\s+", " ", html_lib.unescape(text))


class ConfigParsingTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(Config.MARKET_SUNDAY_DATES, DEFAULT_DATES)
        # Sundays are open by default; the date list narrows specific dates.
        self.assertTrue(Config.SUNDAY_PICKUP_ENABLED)

    def test_env_var_parsing(self):
        d = DEFAULT_DATES
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MARKET_SUNDAY_DATES", None)
            self.assertEqual(_iso_date_list("MARKET_SUNDAY_DATES", d), d)
        with patch.dict(os.environ, {"MARKET_SUNDAY_DATES": ""}):
            self.assertEqual(_iso_date_list("MARKET_SUNDAY_DATES", d), [])
        with patch.dict(os.environ, {"MARKET_SUNDAY_DATES": " 2027-01-10 , 2026-12-06,2026-12-06, nope ,"}):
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


class SundayScheduleTest(unittest.TestCase):
    @freeze_time(THU_NOV_19)
    def test_regular_sundays_are_available_like_saturdays(self):
        from order_window import fulfillment_options, is_pickup_date_available

        for iso in REGULAR_SUNDAYS[1:]:  # Nov 22 is locked (this weekend, Thursday)
            d = date.fromisoformat(iso)
            self.assertEqual(d.weekday(), 6)
            ok, reason = is_pickup_date_available(d)
            self.assertTrue(ok, (iso, reason))
            self.assertEqual(fulfillment_options(d), ("pickup", "delivery"))
        self.assertEqual(fulfillment_options(date(2026, 11, 28)), ("pickup", "delivery"))

    @freeze_time(THU_NOV_19)
    def test_market_sundays_are_available_but_market_only(self):
        from order_window import fulfillment_options, is_pickup_date_available

        for iso in DEFAULT_DATES:
            d = date.fromisoformat(iso)
            ok, reason = is_pickup_date_available(d)
            self.assertTrue(ok, (iso, reason))
            self.assertEqual(fulfillment_options(d), ("market",))

    @freeze_time(THU_NOV_19)
    def test_slots(self):
        from order_window import list_pickup_slots

        slots = {s["date"]: s for s in list_pickup_slots()}
        # Regular Sunday Nov 29: pickup + delivery like Saturday.
        self.assertTrue(slots["2026-11-29"]["available"])
        self.assertTrue(slots["2026-11-29"]["delivery_ok"])
        self.assertFalse(slots["2026-11-29"]["market"])
        self.assertTrue(slots["2026-12-26"]["delivery_ok"])
        # Nov 22 is the weekend we are in, past Wednesday's cutoff.
        self.assertFalse(slots["2026-11-22"]["available"])
        # Market Sundays: available, market only, no delivery.
        for iso in DEFAULT_DATES:
            self.assertTrue(slots[iso]["available"], iso)
            self.assertTrue(slots[iso]["market"], iso)
            self.assertFalse(slots[iso]["delivery_ok"], iso)
        for iso, s in slots.items():
            if s["weekday"] == "saturday":
                self.assertTrue(s["delivery_ok"])
                self.assertFalse(s["market"])

    @freeze_time(THU_NOV_19)
    def test_other_weekdays_still_rejected(self):
        from order_window import is_pickup_date_available

        ok, reason = is_pickup_date_available(date(2026, 12, 4))  # Friday
        self.assertFalse(ok)
        self.assertNotIn("Friday", reason)

    @freeze_time(TUE_DEC_08)
    def test_past_market_date_is_not_offered(self):
        from order_window import (
            is_pickup_date_available,
            list_pickup_slots,
            market_dates_label,
        )

        slots = {s["date"]: s for s in list_pickup_slots()}
        self.assertNotIn("2026-12-06", slots)
        self.assertEqual(
            [d for d, s in slots.items() if s["market"]], ["2026-12-13", "2026-12-20"]
        )
        ok, reason = is_pickup_date_available(date(2026, 12, 6))
        self.assertFalse(ok)
        self.assertIn("already passed", reason)
        self.assertEqual(market_dates_label(), "Sundays Dec 13 and 20")
        self.assertEqual(market_dates_label(joiner="&"), "Sundays Dec 13 & 20")

    @freeze_time(TUE_DEC_01)
    def test_labels(self):
        from order_window import market_dates_label

        self.assertEqual(market_dates_label(), "Sundays Dec 6, 13, and 20")
        self.assertEqual(market_dates_label(joiner="&"), "Sundays Dec 6, 13 & 20")
        with patch.object(Config, "MARKET_SUNDAY_DATES", ["2026-12-20", "2027-01-03"]):
            self.assertEqual(market_dates_label(), "Sundays Dec 20 and Jan 3")
        with patch.object(Config, "MARKET_SUNDAY_DATES", ["2026-12-13"]):
            self.assertEqual(market_dates_label(), "Sunday Dec 13")
        with patch.object(Config, "MARKET_SUNDAY_DATES", []):
            self.assertEqual(market_dates_label(), "")

    def test_cutoff_applies_to_every_sunday_like_its_saturday(self):
        from order_window import is_pickup_date_available

        # Market weekend: Sat Dec 5 / Sun Dec 6. Regular weekend: Sat Nov 28 / Sun Nov 29.
        pairs = [
            (date(2026, 12, 5), date(2026, 12, 6), date(2026, 12, 13)),
            (date(2026, 11, 21), date(2026, 11, 22), date(2026, 11, 29)),
        ]
        with freeze_time(MON_NOV_16):
            sat, sun, _ = pairs[1]
            self.assertTrue(is_pickup_date_available(sat)[0])
            self.assertTrue(is_pickup_date_available(sun)[0])
        with freeze_time("2026-11-19 05:30:00"):  # Wed Nov 18, 11:30 PM CST
            sat, sun, _ = pairs[1]
            self.assertTrue(is_pickup_date_available(sun)[0])
        with freeze_time("2026-11-19 06:30:00"):  # Thu Nov 19, 12:30 AM CST
            sat, sun, next_sun = pairs[1]
            self.assertFalse(is_pickup_date_available(sat)[0])
            ok, why = is_pickup_date_available(sun)
            self.assertFalse(ok)
            self.assertIn("cutoff", why)
            self.assertTrue(is_pickup_date_available(next_sun)[0])
        with freeze_time(WED_DEC_02_LATE):
            sat, sun, _ = pairs[0]
            self.assertTrue(is_pickup_date_available(sat)[0])
            self.assertTrue(is_pickup_date_available(sun)[0])  # market Sunday, open
        with freeze_time(THU_DEC_03_EARLY):
            sat, sun, next_sun = pairs[0]
            ok_sat, why_sat = is_pickup_date_available(sat)
            ok_sun, why_sun = is_pickup_date_available(sun)
            self.assertFalse(ok_sat)
            self.assertFalse(ok_sun)
            self.assertEqual(why_sat, why_sun)  # same instant, same message
            self.assertTrue(is_pickup_date_available(next_sun)[0])

    @freeze_time(THU_NOV_19)
    def test_same_week_message_mentions_sunday(self):
        from order_window import same_week_status

        status = same_week_status()
        self.assertFalse(status["same_week_open"])
        self.assertIn("future Saturday or Sunday", status["message"])

    def test_empty_list_makes_every_sunday_regular(self):
        from order_window import fulfillment_options, market_active

        with freeze_time(THU_NOV_19), patch.object(Config, "MARKET_SUNDAY_DATES", []):
            self.assertFalse(market_active())
            self.assertEqual(
                fulfillment_options(date(2026, 12, 6)), ("pickup", "delivery")
            )

    @freeze_time(TUE_DEC_22)
    def test_after_the_last_date_market_copy_turns_off_but_sundays_stay_open(self):
        from order_window import is_pickup_date_available, market_active

        self.assertFalse(market_active())
        self.assertTrue(is_pickup_date_available(date(2026, 12, 27))[0])


class SundayOrderPostTest(unittest.TestCase):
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
            # Stripe off: an accepted date reaches only the "card required" error.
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

    def post(self, pickup_date: str, fulfillment: str = "pickup", **extra) -> str:
        page = self.client.get("/order").get_data(as_text=True)
        token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
        data = {
            "csrf_token": token,
            "customer_name": "Pat",
            "customer_email": "pat@example.com",
            "customer_phone": "512-555-0199",
            "fulfillment": fulfillment,
            "pickup_date": pickup_date,
            "pack_chocolate_chip": "6",
        }
        if fulfillment == "delivery":
            data["delivery_zip"] = "78746"
            data["address"] = "1 Main St, Austin, TX 78746"
        data.update(extra)
        resp = self.client.post("/order", data=data).get_data(as_text=True)
        # Only the flashed error messages, so static page copy cannot match.
        flashes = re.findall(r'<li class="flash [^"]*">(.*?)</li>', resp, re.S)
        return " | ".join(html_lib.unescape(f).strip() for f in flashes)

    def assert_accepted(self, flashes: str):
        # Only the Stripe-off error remains: nothing about the date or fulfillment.
        self.assertEqual(
            flashes, "Card payment is required. Online checkout is temporarily unavailable."
        )

    @freeze_time(THU_NOV_19)
    def test_non_market_sunday_accepts_cottage_pickup(self):
        for iso in ("2026-11-29", "2026-12-27"):
            self.assert_accepted(self.post(iso, "pickup"))

    @freeze_time(THU_NOV_19)
    def test_non_market_sunday_accepts_delivery_like_saturday(self):
        for iso in ("2026-11-29", "2026-12-27", "2026-11-28"):  # Sun, Sun, Sat
            self.assert_accepted(self.post(iso, "delivery"))
        # Same $20 minimum on Sunday as on Saturday.
        for iso in ("2026-11-29", "2026-11-28"):
            low = self.post(iso, "delivery", pack_chocolate_chip="0", single_chocolate_chip="1")
            self.assertIn("Delivery requires a cookie total of at least $20.00", low)
        # Same delivery ZIP list.
        for iso in ("2026-11-29", "2026-11-28"):
            bad = self.post(iso, "delivery", delivery_zip="99999")
            self.assertIn("we only deliver to ZIP codes", bad)

    @freeze_time(THU_NOV_19)
    def test_market_sunday_accepts_market_pickup(self):
        for iso in DEFAULT_DATES:
            self.assert_accepted(self.post(iso, "market"))

    @freeze_time(THU_NOV_19)
    def test_market_sunday_rejects_delivery(self):
        for iso in DEFAULT_DATES:
            flashes = self.post(iso, "delivery")
            self.assertIn("market pickup only at the Triangle Farmers Market", flashes)
            self.assertIn("Delivery is not available on market days", flashes)

    @freeze_time(THU_NOV_19)
    def test_market_sunday_rejects_cottage_pickup(self):
        for iso in DEFAULT_DATES:
            flashes = self.post(iso, "pickup")
            self.assertIn("market pickup only at the Triangle Farmers Market", flashes)
            self.assertIn("Cottage pickup is not available on market days", flashes)

    @freeze_time(THU_NOV_19)
    def test_market_pickup_rejected_off_market_days(self):
        for iso in ("2026-11-28", "2026-11-29", "2026-12-05", "2026-12-27"):
            flashes = self.post(iso, "market")
            self.assertIn("Market pickup is only available on market days", flashes)

    @freeze_time(TUE_DEC_08)
    def test_server_rejects_past_market_date(self):
        flashes = self.post("2026-12-06", "market")
        self.assertIn("That date has already passed.", flashes)

    @freeze_time(THU_DEC_03_EARLY)
    def test_server_applies_cutoff_to_sundays(self):
        # Market Sunday Dec 6 (locked with its Saturday)...
        self.assertIn("Same-week cutoff was Wednesday 11:59 PM", self.post("2026-12-06", "market"))
        self.assertIn("Same-week cutoff was Wednesday 11:59 PM", self.post("2026-12-05", "pickup"))
        # ...next weekend still open.
        self.assert_accepted(self.post("2026-12-13", "market"))
        self.assert_accepted(self.post("2026-12-12", "delivery"))

    @freeze_time(THU_NOV_19)
    def test_server_applies_cutoff_to_regular_sunday(self):
        # Nov 22 is this weekend: Thursday, after Wednesday's cutoff.
        for fulfillment in ("pickup", "delivery"):
            self.assertIn(
                "Same-week cutoff was Wednesday 11:59 PM", self.post("2026-11-22", fulfillment)
            )
        with freeze_time(MON_NOV_16):
            for fulfillment in ("pickup", "delivery"):
                self.assert_accepted(self.post("2026-11-22", fulfillment))

    @freeze_time(THU_NOV_19)
    def test_empty_list_server_treats_listed_dates_as_regular_sundays(self):
        with patch.object(Config, "MARKET_SUNDAY_DATES", []):
            for fulfillment in ("pickup", "delivery"):
                self.assert_accepted(self.post("2026-12-06", fulfillment))
            self.assertIn(
                "Market pickup is only available on market days",
                self.post("2026-12-06", "market"),
            )

    @freeze_time(THU_NOV_19)
    def test_market_order_is_stored_as_pickup_with_a_note(self):
        from app import app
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
            page = self.client.get("/order").get_data(as_text=True)
            token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
            data = {
                "csrf_token": token,
                "customer_name": "Pat",
                "customer_email": "pat@example.com",
                "customer_phone": "512-555-0199",
                "fulfillment": "market",
                "pickup_date": "2026-12-06",
                "pack_chocolate_chip": "6",
                "notes": "extra napkins",
            }
            resp = self.client.post("/order", data=data)
        self.assertEqual(resp.status_code, 200)
        orders = list_orders(paid_only=False)
        self.assertEqual(len(orders), 1)
        o = orders[0]
        self.assertEqual(o["fulfillment"], "pickup")
        self.assertEqual(o["pickup_day"], "sunday")
        self.assertEqual(o["pickup_date"], "2026-12-06")
        self.assertIn("MARKET PICKUP: Triangle Farmers Market, 10am-2pm", o["notes"])
        self.assertIn("extra napkins", o["notes"])
        self.assertEqual(captured["create"]["metadata"]["pickup_day"], "sunday")


class SundayPagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()

    def get(self, path: str) -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    FULFILLMENT = (
        "Saturday or Sunday cottage pickup or local delivery, plus market pickup at the "
        "Triangle Farmers Market on Sundays Dec 6, 13, and 20 "
        "(10am-2pm; those Sundays are market pickup only)"
    )

    @freeze_time(THU_NOV_19)
    def test_copy_on_public_pages(self):
        for path in ("/", "/order", "/story", "/markets", "/blog"):
            text = visible_text(self.get(path))
            self.assertIn(self.FULFILLMENT, text, path)
        footer = visible_text(self.get("/blog"))
        self.assertIn("722 W. 46th St.", footer)

    @freeze_time(THU_NOV_19)
    def test_no_paused_or_saturday_only_copy(self):
        # "paused" is only allowed on /markets once no market dates remain.
        for path in ("/", "/order", "/story", "/links", "/blog", "/markets"):
            page = self.get(path)
            text = visible_text(page)
            for bad in ("paused", "Saturday only", "only Saturday", "Saturday local delivery", "Saturday delivery"):
                self.assertNotIn(bad, text, (path, bad))
                self.assertNotIn(bad, page, (path, bad))
        # meta descriptions too
        for path in ("/", "/order", "/markets", "/links", "/blog"):
            for m in re.findall(r'<meta (?:name="description"|property="og:description") content="([^"]*)"', self.get(path)):
                self.assertNotIn("Saturday local delivery", m)
                self.assertNotIn("paused", m)

    @freeze_time(THU_NOV_19)
    def test_markets_page_lists_dates_and_nothing_extra(self):
        page = self.get("/markets")
        text = visible_text(page)
        self.assertNotIn("paused", page)
        self.assertIn("Sundays Dec 6, 13, and 20, 10am-2pm", text)
        self.assertIn("Triangle Commons Pocket Park", text)
        self.assertIn("722 W. 46th St., Austin, TX 78751", text)
        for extra in ("booth", "Booth", "45th and Guadalupe", "every Sunday", "starting November"):
            self.assertNotIn(extra, page)

    @freeze_time(THU_NOV_19)
    def test_nav_footer_and_sitemap_include_markets(self):
        self.assertIn('<a href="/markets">Markets</a>', self.get("/"))
        self.assertIn("/markets</loc>", self.get("/sitemap.xml"))

    @freeze_time(THU_NOV_19)
    def test_order_page_offers_regular_sundays_and_market_option(self):
        page = self.get("/order")
        self.assertIn('data-sunday-pickup="1"', page)
        self.assertIn('id="sunday-market-note"', page)
        # The market radio exists but is disabled and hidden until a market day is picked.
        self.assertRegex(page, r'<label id="fulfillment-market-label" hidden>\s*<input type="radio" name="fulfillment" value="market" id="fulfillment-market" disabled')
        slots = json_slots(page)
        by_date = {s["date"]: s for s in slots}
        for iso in ("2026-11-29", "2026-12-27", "2026-12-26"):
            self.assertTrue(by_date[iso]["delivery_ok"], iso)
            self.assertFalse(by_date[iso]["market"], iso)
        for iso in DEFAULT_DATES:
            self.assertFalse(by_date[iso]["delivery_ok"], iso)
            self.assertTrue(by_date[iso]["market"], iso)
        text = visible_text(page)
        self.assertIn("Saturday and Sunday delivery is available", text)
        self.assertNotIn("Select a Saturday.", text)

    @freeze_time(THU_NOV_19)
    def test_links_page_market_line_and_meta(self):
        page = self.get("/links")
        self.assertIn(
            "<strong>Find us at the Triangle Farmers Market: Sundays Dec 6, 13 &amp; 20, 10am-2pm.</strong> 722 W. 46th St., card only.",
            page,
        )
        self.assertIn("Order online for Saturday or Sunday cottage pickup or local delivery.", page)
        metas = re.findall(
            r'<meta (?:name="description"|property="og:description") content="([^"]*)"', page
        )
        self.assertEqual(len(metas), 2)
        for m in metas:
            self.assertIn("Triangle Farmers Market", m)
            self.assertIn("Sundays Dec 6, 13 &amp; 20", m)

    @freeze_time(THU_NOV_19)
    def test_blog_posts(self):
        tri = self.get("/blog/triangle-farmers-market-austin")
        self.assertIn("Find Us at the Triangle Farmers Market in Austin This Sunday", tri)
        self.assertIn("is canceled.", tri)
        text = visible_text(tri)
        self.assertIn(
            "Update (Nov 19, 2026): We're back at the Triangle Farmers Market on "
            "Sundays, Dec 6, 13, and 20, 10am-2pm, at Triangle Commons Pocket Park, "
            "722 W. 46th St. You can also order online for weekend cottage pickup or "
            "local delivery, or for market pickup on those Sundays.",
            text,
        )
        self.assertIn("order online for weekend cottage pickup or local delivery.", text)
        self.assertLess(text.index("is canceled."), text.index("We're back"))
        for slug in (
            "fresh-cookie-delivery-austin",
            "cookie-gift-box-austin",
            "corporate-cookies-austin",
            "what-does-miso-do-in-cookies",
        ):
            page = self.get(f"/blog/{slug}")
            body = visible_text(page)
            self.assertIn("Triangle Farmers Market", body, slug)
            self.assertIn("Dec 6, 13, and 20", body, slug)
            self.assertIn("market pickup only", body, slug)
        for slug in (
            "fresh-cookie-delivery-austin",
            "cookie-gift-box-austin",
            "corporate-cookies-austin",
            "what-does-miso-do-in-cookies",
            "triangle-farmers-market-austin",
            "small-batch-cookies-austin",
            "sweet-and-salty-cookies",
            "soft-center-cookies-texture-guide",
        ):
            page = self.get(f"/blog/{slug}")
            for bad in ("every Sunday", "Friday", "Saturday local delivery", "paused", "Saturday only", "no Sunday delivery", "No Sunday delivery"):
                self.assertNotIn(bad, page, (slug, bad))

    @freeze_time(THU_NOV_19)
    def test_no_friday_or_every_sunday_anywhere(self):
        for path in ("/", "/order", "/story", "/markets", "/links", "/blog", "/sitemap.xml"):
            page = self.get(path)
            self.assertNotIn("Friday", page, path)
            self.assertNotIn("every Sunday", page, path)

    @freeze_time(TUE_DEC_08)
    def test_copy_drops_past_dates(self):
        text = visible_text(self.get("/markets"))
        self.assertIn("Sundays Dec 13 and 20, 10am-2pm", text)
        self.assertNotIn("Dec 6", text)

    @freeze_time(TUE_DEC_22)
    def test_after_last_date_markets_pause_but_sundays_stay_open(self):
        markets = self.get("/markets")
        self.assertIn("appearances are paused for now", markets)
        # The paused market page must not imply Sunday pickup is paused.
        self.assertIn("Saturday or Sunday cottage pickup or local delivery", visible_text(markets))
        self.assertNotIn('<a href="/markets">', self.get("/"))
        self.assertNotIn("/markets</loc>", self.get("/sitemap.xml"))
        links = self.get("/links")
        self.assertNotIn("Find us at the Triangle", links)
        self.assertIn("Saturday or Sunday cottage pickup or local delivery", links)
        order = self.get("/order")
        self.assertIn('data-sunday-pickup="1"', order)
        self.assertNotIn('id="fulfillment-market-label"', order)
        for s in json_slots(order):
            self.assertFalse(s["market"])
        for path in ("/", "/order", "/story"):
            text = visible_text(self.get(path))
            self.assertNotIn("Triangle", text, path)
            self.assertNotIn("Saturday only", text, path)
            self.assertIn("Saturday or Sunday cottage pickup or local delivery", text, path)

    @freeze_time(THU_NOV_19)
    def test_emptied_list_all_sundays_regular_no_market_copy(self):
        with patch.object(Config, "MARKET_SUNDAY_DATES", []):
            markets = self.get("/markets")
            self.assertIn("appearances are paused for now", visible_text(markets))
            self.assertNotIn("Dec 6", markets)
            self.assertNotIn('<a href="/markets">', self.get("/"))
            self.assertNotIn("/markets</loc>", self.get("/sitemap.xml"))
            order = self.get("/order")
            self.assertNotIn('id="fulfillment-market-label"', order)
            story = visible_text(self.get("/story"))
            self.assertNotIn("Triangle", story)
            self.assertIn("Saturday or Sunday cottage pickup or local delivery", story)
            self.assertNotIn("Find us at the Triangle", self.get("/links"))


def json_slots(page: str) -> list:
    import json

    raw = re.search(r"data-pickup-slots='([^']*)'", page).group(1)
    return json.loads(html_lib.unescape(raw))


class EnvOverrideSubprocessTest(unittest.TestCase):
    """Env vars in a fresh interpreter."""

    SCRIPT = textwrap.dedent(
        """
        from freezegun import freeze_time
        with freeze_time("2026-11-19 18:00:00"):
            from app import app
            from order_window import list_pickup_slots
            c = app.test_client()
            markets = c.get("/markets").get_data(as_text=True)
            sitemap = c.get("/sitemap.xml").get_data(as_text=True)
            home = c.get("/").get_data(as_text=True)
            slots = list_pickup_slots()
            sundays = [s["date"] for s in slots if s["weekday"] == "sunday"]
            market = [s["date"] for s in slots if s["market"]]
            print("SUNDAYS=" + ",".join(sundays))
            print("MARKET=" + ",".join(market))
            print("PAUSED=" + str("appearances are paused for now" in markets))
            print("SITEMAP_MARKETS=" + str("/markets</loc>" in sitemap))
            print("NAV_MARKETS=" + str('<a href="/markets">Markets</a>' in home))
        """
    )

    def run_with(self, **env_overrides):
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("MARKET_SUNDAY_DATES", "SUNDAY_PICKUP_ENABLED")
        }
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
        return dict(
            line.split("=", 1) for line in out.stdout.splitlines() if "=" in line
        )

    def test_unset_uses_defaults(self):
        r = self.run_with()
        self.assertIn("2026-11-22", r["SUNDAYS"].split(","))  # regular Sundays offered
        self.assertIn("2026-11-29", r["SUNDAYS"].split(","))
        self.assertEqual(r["MARKET"], ",".join(DEFAULT_DATES))
        self.assertEqual(r["PAUSED"], "False")
        self.assertEqual(r["SITEMAP_MARKETS"], "True")
        self.assertEqual(r["NAV_MARKETS"], "True")

    def test_empty_market_dates_env_means_no_market_days(self):
        r = self.run_with(MARKET_SUNDAY_DATES="")
        self.assertIn("2026-12-06", r["SUNDAYS"].split(","))  # now a regular Sunday
        self.assertEqual(r["MARKET"], "")
        self.assertEqual(r["PAUSED"], "True")
        self.assertEqual(r["SITEMAP_MARKETS"], "False")
        self.assertEqual(r["NAV_MARKETS"], "False")

    def test_env_var_overrides_dates(self):
        r = self.run_with(MARKET_SUNDAY_DATES="2026-12-13")
        self.assertEqual(r["MARKET"], "2026-12-13")
        self.assertEqual(r["PAUSED"], "False")

    def test_flag_false_env_is_the_nov_14_pause(self):
        for value in ("false", "0", "off"):
            r = self.run_with(SUNDAY_PICKUP_ENABLED=value)
            self.assertEqual(r["SUNDAYS"], "", value)
            self.assertEqual(r["MARKET"], "", value)
            self.assertEqual(r["PAUSED"], "True", value)
            self.assertEqual(r["SITEMAP_MARKETS"], "False", value)
            self.assertEqual(r["NAV_MARKETS"], "False", value)


if __name__ == "__main__":
    unittest.main()
