"""SUNDAY_PICKUP_ENABLED switch (default True).

Flag off (SUNDAY_PICKUP_ENABLED=false) is the Nov 14 pause: Saturdays only, every
Sunday rejected (MARKET_SUNDAY_DATES is ignored), no Sunday or market copy on public
pages, /markets shows the paused note and drops out of nav + sitemap.
Flag on: regular Sundays work like Saturdays. Market-Sunday behaviour is tested in
tests/test_market_sundays.py.
"""

from __future__ import annotations

import html as html_lib
import re
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytz
from freezegun import freeze_time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402

TZ = pytz.timezone("America/Chicago")
BEFORE_CUTOFF = TZ.localize(datetime(2026, 11, 18, 12, 0, 0))  # Wed noon
AFTER_CUTOFF = TZ.localize(datetime(2026, 11, 19, 12, 0, 0))  # Thu noon
SATURDAY = date(2026, 11, 21)
SUNDAY = date(2026, 11, 22)
PAUSED_SENTENCE = (
    "Our Triangle Farmers Market appearances are paused for now. "
    "Check Instagram @scratchcookiecottage for updates."
)
BANNED = ("Sunday", "Triangle", "722 W")


def flag(value: bool):
    """Patch SUNDAY_PICKUP_ENABLED. MARKET_SUNDAY_DATES is deliberately left at its
    default: with the flag off the market dates must be ignored."""
    return patch.object(Config, "SUNDAY_PICKUP_ENABLED", value)


def visible_text(page: str) -> str:
    """Rough tag strip so a sentence split by an <a> can be matched."""
    text = re.sub(r"<[^>]+>", "", page)
    return re.sub(r"\s+", " ", html_lib.unescape(text))


class SundayPauseScheduleTest(unittest.TestCase):
    def test_default_flag_is_on(self):
        self.assertTrue(Config.SUNDAY_PICKUP_ENABLED)

    def test_flag_off_offers_no_sunday_slots_and_rejects_sundays(self):
        from order_window import (
            is_pickup_date_available,
            list_pickup_slots,
            same_week_status,
        )

        with flag(False):
            slots = list_pickup_slots(at=BEFORE_CUTOFF)
            self.assertTrue(slots)
            self.assertTrue(all(s["weekday"] == "saturday" for s in slots))
            self.assertTrue(all(date.fromisoformat(s["date"]).weekday() == 5 for s in slots))
            self.assertIn(SATURDAY.isoformat(), {s["date"] for s in slots})
            self.assertNotIn(SUNDAY.isoformat(), {s["date"] for s in slots})

            ok, reason = is_pickup_date_available(SUNDAY, BEFORE_CUTOFF)
            self.assertFalse(ok)
            self.assertNotIn("Sunday", reason)
            self.assertTrue(is_pickup_date_available(SATURDAY, BEFORE_CUTOFF)[0])

            for at in (BEFORE_CUTOFF, AFTER_CUTOFF):
                msg = same_week_status(at)["message"]
                self.assertNotIn("Sunday", msg)
                self.assertNotIn("Sun", msg)
            self.assertTrue(same_week_status(BEFORE_CUTOFF)["same_week_open"])

    def test_flag_on_regular_sunday_behaves_like_saturday(self):
        from order_window import (
            is_pickup_date_available,
            list_pickup_slots,
            same_week_status,
        )

        with flag(True):
            slots = list_pickup_slots(at=BEFORE_CUTOFF)
            by_date = {s["date"]: s for s in slots}
            sun = by_date[SUNDAY.isoformat()]
            self.assertEqual(sun["weekday"], "sunday")
            self.assertTrue(sun["available"])
            self.assertTrue(sun["delivery_ok"])
            self.assertFalse(sun["market"])
            self.assertTrue(is_pickup_date_available(SUNDAY, BEFORE_CUTOFF)[0])
            self.assertIn("Sat/Sun", same_week_status(BEFORE_CUTOFF)["message"])
            self.assertIn("Saturday or Sunday", same_week_status(AFTER_CUTOFF)["message"])
            ok, reason = is_pickup_date_available(date(2026, 11, 20), BEFORE_CUTOFF)
            self.assertFalse(ok)
            self.assertIn("Saturdays and Sundays", reason)

    def test_flag_off_ignores_market_dates(self):
        from order_window import market_active, market_sunday_dates

        with flag(False):
            self.assertTrue(Config.MARKET_SUNDAY_DATES)  # list itself is untouched
            self.assertEqual(market_sunday_dates(), [])
            self.assertFalse(market_active(BEFORE_CUTOFF))


class SundayPausePagesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app import app

        app.config["TESTING"] = True
        cls.app = app
        cls.client = app.test_client()

    def get(self, path: str) -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200, path)
        return resp.get_data(as_text=True)

    def test_markets_paused_message_when_off(self):
        with flag(False):
            page = self.get("/markets")
        text = visible_text(page)
        self.assertIn(PAUSED_SENTENCE, text)
        self.assertIn('href="https://www.instagram.com/scratchcookiecottage/"', page)
        self.assertIn('href="/order"', page)
        # The paused sentence is the only Triangle mention; no Sunday or address.
        self.assertEqual(page.count("Triangle"), 1)
        self.assertNotIn("Sunday", page)
        self.assertNotIn("722 W", page)
        self.assertNotIn("Directions", page)

    @freeze_time("2026-11-19 18:00:00")
    def test_markets_page_returns_when_on(self):
        with flag(True):
            page = self.get("/markets")
        self.assertNotIn("paused for now", page)
        self.assertIn("722 W. 46th St.", page)
        self.assertIn("Sunday", page)

    @freeze_time("2026-11-19 18:00:00")
    def test_sitemap_and_nav_gate_markets(self):
        with flag(False):
            sitemap = self.get("/sitemap.xml")
            home = self.get("/")
        self.assertNotIn("/markets<", sitemap)
        self.assertIn("/links<", sitemap)
        self.assertIn("/blog/triangle-farmers-market-austin<", sitemap)
        self.assertNotIn('href="/markets"', home)

        with flag(True):
            sitemap_on = self.get("/sitemap.xml")
            home_on = self.get("/")
        self.assertIn("/markets<", sitemap_on)
        self.assertIn('href="/markets"', home_on)

    @freeze_time("2026-11-19 18:00:00")
    def test_order_page_marks_saturday_only(self):
        with flag(False):
            page = self.get("/order")
        self.assertIn('data-sunday-pickup="0"', page)
        self.assertNotIn('"weekday": "sunday"', page)
        with flag(True):
            page_on = self.get("/order")
        self.assertIn('data-sunday-pickup="1"', page_on)
        self.assertIn('"weekday": "sunday"', page_on)

    def test_public_pages_have_no_sunday_or_market_copy_when_off(self):
        from blog import get_post
        from flask import render_template

        clean_paths = (
            "/",
            "/order",
            "/story",
            "/links",
            "/blog/small-batch-cookies-austin",
            "/blog/sweet-and-salty-cookies",
            "/blog/soft-center-cookies-texture-guide",
        )
        with flag(False):
            for path in clean_paths:
                page = self.get(path)
                for word in BANNED:
                    with self.subTest(path=path, word=word):
                        self.assertNotIn(word, page)

            # /blog lists the Triangle post by its (unchanged) title and
            # description; everything else on the index must be clean.
            blog = self.get("/blog")
            tri = get_post("triangle-farmers-market-austin")
            # The fresh-cookie-delivery description is static front matter that
            # names the December market Sundays (it cannot follow the flag).
            fresh = get_post("fresh-cookie-delivery-austin")
            for piece in (tri["title"], tri["description"], fresh["description"]):
                blog = blog.replace(str(html_lib.escape(piece)), "")
                blog = blog.replace(piece, "")
            for word in BANNED:
                with self.subTest(path="/blog (minus Triangle card)", word=word):
                    self.assertNotIn(word, blog)

            with self.app.test_request_context("/"):
                closed = render_template("order_closed.html", message="Orders are open.")
            for word in BANNED:
                with self.subTest(path="order_closed.html", word=word):
                    self.assertNotIn(word, closed)

            # Triangle post keeps its cancel notice and body; no Sunday pickup offer.
            tri_page = self.get("/blog/triangle-farmers-market-austin")
            self.assertIn("is canceled", tri_page)
            self.assertNotIn("Sunday pickup at the Triangle market", tri_page)
            self.assertIn("for weekend cottage pickup or local delivery.", tri_page)

    @freeze_time("2026-11-19 18:00:00")
    def test_server_rejects_sunday_when_off_and_accepts_when_on(self):
        from db import init_db

        sunday = date.today() + timedelta(days=10)
        while sunday.weekday() != 6:
            sunday += timedelta(days=1)
        saturday = sunday - timedelta(days=1)

        old_db = Config.DATABASE_PATH
        old_secret = Config.STRIPE_SECRET_KEY
        old_pub = Config.STRIPE_PUBLISHABLE_KEY
        tmp = tempfile.TemporaryDirectory()
        try:
            Config.DATABASE_PATH = str(Path(tmp.name) / "orders.db")
            # Stripe off: an accepted date reaches only the "card required" error.
            Config.STRIPE_SECRET_KEY = ""
            Config.STRIPE_PUBLISHABLE_KEY = ""
            init_db()

            def post(pickup_date: str, fulfillment: str = "pickup") -> str:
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
                return self.client.post("/order", data=data).get_data(as_text=True)

            with flag(False):
                for fulfillment in ("pickup", "delivery"):
                    html = post(sunday.isoformat(), fulfillment)
                    self.assertIn("Pickup is only available on Saturdays.", html)
                    self.assertNotIn("Triangle", html)
                sat = post(saturday.isoformat(), "pickup")
                self.assertIn("Card payment is required", sat)
                self.assertNotIn("only available on Saturdays", sat)
                missing = post("", "pickup")
                self.assertIn("Please select a Saturday pickup date", missing)

            with flag(True):
                html = post(sunday.isoformat(), "pickup")
                self.assertIn("Card payment is required", html)
                self.assertNotIn("only available on Saturdays", html)
        finally:
            Config.DATABASE_PATH = old_db
            Config.STRIPE_SECRET_KEY = old_secret
            Config.STRIPE_PUBLISHABLE_KEY = old_pub
            tmp.cleanup()

    @freeze_time("2026-11-19 18:00:00")
    def test_story_paragraphs_gate(self):
        with flag(False):
            paras = Config.story_paragraphs()
            self.assertEqual(len(paras), len(Config.STORY_PARAGRAPHS))
            self.assertFalse(any("Sunday" in p or "Triangle" in p for p in paras))
            self.assertNotIn("Sunday", Config.pickup_note())
        with flag(True):
            paras = Config.story_paragraphs()
            self.assertEqual(paras[2], Config.STORY_PICKUP_PARAGRAPH_WEEKEND)
            self.assertIn("Saturday or Sunday cottage pickup or local delivery", paras[2])
            self.assertEqual(Config.pickup_note(), Config.PICKUP_NOTE)


if __name__ == "__main__":
    unittest.main()
