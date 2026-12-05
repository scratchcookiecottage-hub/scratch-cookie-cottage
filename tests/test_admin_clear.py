"""Finished orders stay out of the working list and the packing-label set.

The Friday "(earlier orders)" row is only a count of open Friday orders
inside the selected week. It is not a second query. These tests cover the
ways an earlier or finished order was still ending up on the current
dashboard and in the label PDF, and the Clear / Show cleared / Restore flow.
"""

from __future__ import annotations

import io
import re
import sqlite3
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from freezegun import freeze_time  # noqa: E402

from config import Config  # noqa: E402

APP = {"X-SCC-App": "test-clear-gate"}
# Saturday Dec 5, 2026, noon UTC (morning in Chicago). The Wednesday cutoff
# for this weekend has passed, so the next weekend customers can order is
# Dec 12. The kitchen is still packing Dec 5–6.
SATURDAY = "2026-12-05 18:00:00"
THIS_WEEK = "2026-11-30"  # Monday of Dec 5
NEXT_WEEK = "2026-12-07"  # Monday of Dec 12, what current_batch_week() returns
OCTOBER_WEEK = "2026-10-19"  # Monday of Friday, Oct 23, 2026
QTY_OFF = (
    "&qty_chocolate_chip=0&qty_macadamia=0&qty_salted_caramel=0"
    "&qty_peanut_butter=0&qty_seasonal=0"
)


def _pdf_text(data: bytes) -> str:
    pages = PdfReader(io.BytesIO(data)).pages
    return "\n".join(" ".join((page.extract_text() or "").split()) for page in pages)


def _order(**overrides) -> dict:
    data = {
        "order_number": "SCC-TEST",
        "created_at": "2026-10-20T15:00:00-05:00",
        "customer_name": "October Pat",
        "customer_email": "pat@example.com",
        "customer_phone": "512-555-0100",
        "fulfillment": "pickup",
        "pickup_day": "friday",
        "pickup_date": "2026-10-23",
        "address": "",
        "notes": "",
        "items": [
            {
                "id": "pack_chocolate_chip",
                "cookie_id": "chocolate_chip",
                "kind": "six_pack_cookie",
                "name": "Brown Butter Chocolate Chip (in 6-pack)",
                "qty": 6,
                "cookies_per_unit": 1,
                "unit_price_cents": 0,
                "line_total_cents": 0,
            },
            {
                "id": "six_pack",
                "cookie_id": None,
                "kind": "six_pack_fee",
                "name": "Build-your-own 6-pack × 1",
                "qty": 1,
                "cookies_per_unit": 0,
                "unit_price_cents": 2000,
                "line_total_cents": 2000,
            },
        ],
        "subtotal_cents": 2000,
        "delivery_fee_cents": 0,
        "total_cents": 2000,
        "payment_method": "stripe",
        "payment_status": "paid",
        "batch_week": THIS_WEEK,
        "status": "picked_up",
    }
    data.update(overrides)
    return data


def _single(cookie_id: str, name: str) -> list[dict]:
    return [
        {
            "id": f"single_{cookie_id}",
            "cookie_id": cookie_id,
            "kind": "single",
            "name": f"{name} (individual)",
            "qty": 1,
            "cookies_per_unit": 1,
            "unit_price_cents": 400,
            "line_total_cents": 400,
        }
    ]


class AdminFinishedOrdersTest(unittest.TestCase):
    def setUp(self):
        from app import app
        from db import init_db

        app.config["TESTING"] = True
        self.app = app
        self.client = app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(Config, "DATABASE_PATH", str(Path(self.tmp.name) / "orders.db")),
            patch.object(Config, "PUSH_REGISTER_SECRET", "test-clear-gate"),
        ]
        for item in self.patches:
            item.start()
        init_db()
        with self.client.session_transaction() as sess:
            sess["admin"] = True

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.tmp.cleanup()

    def _add(self, **overrides) -> dict:
        from db import create_order

        payload = _order(**overrides)
        create_order(payload)
        return payload

    def _get(self, path: str):
        return self.client.get(path, headers=APP)

    def _post(self, path: str, data: dict):
        return self.client.post(path, data=data, headers=APP)

    def _token(self, html: str) -> str:
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        self.assertIsNotNone(match, html[:500])
        return match.group(1)

    def _labels(self, batch: str, **extra) -> bytes:
        query = f"/admin/print/labels.pdf?batch={batch}{QTY_OFF}"
        for key, value in extra.items():
            query += f"&{key}={value}"
        resp = self._get(query)
        self.assertEqual(resp.status_code, 200, resp.status_code)
        self.assertEqual(resp.mimetype, "application/pdf")
        return resp.data

    def test_calendar_anchors(self):
        self.assertEqual(date(2026, 12, 5).weekday(), 5)  # Saturday
        self.assertEqual(date(2026, 10, 23).weekday(), 4)  # Friday
        self.assertEqual(date(2026, 12, 4).weekday(), 4)  # Friday of this week
        self.assertEqual(date(2026, 12, 6).weekday(), 6)  # market Sunday

    def test_finished_earlier_order_is_not_the_current_list_or_print_set(self):
        """The screenshot: a picked-up Friday, Oct 23 order on the dashboard.

        Stored on the current week on purpose, which is the failure mode
        where the row rides along even though its pickup date is earlier.
        """
        from order_window import current_batch_week, fulfillment_batch_week

        self._add(
            order_number="SCC-OCT",
            customer_name="October Pat",
            pickup_day="friday",
            pickup_date="2026-10-23",
            batch_week=THIS_WEEK,
            status="picked_up",
            total_cents=2000,
        )
        self._add(
            order_number="SCC-SAM",
            customer_name="Saturday Sam",
            pickup_day="saturday",
            pickup_date="2026-12-05",
            batch_week=THIS_WEEK,
            status="confirmed",
            total_cents=400,
            items=_single("macadamia", "Macadamia White Chocolate"),
            subtotal_cents=400,
        )
        self._add(
            order_number="SCC-MKT",
            customer_name="Market Pat",
            pickup_day="sunday",
            pickup_date="2026-12-06",
            batch_week=OCTOBER_WEEK,
            status="confirmed",
            total_cents=400,
            notes="MARKET PICKUP: Triangle Farmers Market, 10am-2pm",
            items=_single("chocolate_chip", "Brown Butter Chocolate Chip"),
            subtotal_cents=400,
        )

        with freeze_time(SATURDAY):
            self.assertEqual(fulfillment_batch_week(), THIS_WEEK)
            self.assertEqual(current_batch_week(), NEXT_WEEK)

            page = self._get("/admin")
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn(f'value="{THIS_WEEK}" selected', html)
            self.assertNotIn(f'value="{OCTOBER_WEEK}" selected', html)
            self.assertNotIn(f'value="{NEXT_WEEK}" selected', html)
            self.assertIn("Weekend of December 05, 2026", html)
            self.assertIn("Saturday Sam", html)
            self.assertIn("Market Pat", html)
            self.assertNotIn("October Pat", html)
            self.assertNotIn("Friday pickups/deliveries (earlier orders)", html)
            self.assertIn("<span>6-packs sold</span><strong>0</strong>", html)
            self.assertIn("<span>Individual singles sold</span><strong>2</strong>", html)
            self.assertIn("<span>Saturday pickups/deliveries</span><strong>1</strong>", html)
            self.assertIn("<span>Sunday pickups/deliveries</span><strong>1</strong>", html)

            for extra in ({}, {"size": "mini"}, {"inline": "1"}, {"size": "mini", "inline": "1"}):
                text = _pdf_text(self._labels(THIS_WEEK, **extra))
                self.assertIn("SATURDAY SAM", text)
                self.assertIn("MARKET PAT", text)
                self.assertIn("MARKET", text)
                self.assertIn("Triangle Farmers Market", text)
                self.assertNotIn("OCTOBER PAT", text)
                self.assertNotIn("SCC-OCT", text)

            listed = self._get(f"/admin/print/orders?batch={THIS_WEEK}").get_data(as_text=True)
            self.assertIn("Saturday Sam", listed)
            self.assertNotIn("October Pat", listed)
            baked = self._get(f"/admin/print/counts?batch={THIS_WEEK}").get_data(as_text=True)
            self.assertNotIn("October Pat", baked)
            self.assertIn("2 order(s)", baked)
            self.assertIn("<strong>6-packs:</strong> 0", baked)
            self.assertIn("<strong>Singles:</strong> 2", baked)

            # Opening the October week directly still leaves the finished row out.
            october = self._get(f"/admin?batch={OCTOBER_WEEK}").get_data(as_text=True)
            self.assertNotIn("October Pat", october)
            self.assertIn("<span>6-packs sold</span><strong>0</strong>", october)
            self.assertIn("No open orders for this batch.", october)
            shown = self._get(f"/admin?batch={OCTOBER_WEEK}&show_cleared=1").get_data(as_text=True)
            self.assertIn("October Pat", shown)
            self.assertIn("$20.00", shown)
            self.assertIn("picked_up", shown)
            self.assertIn("<span>6-packs sold</span><strong>0</strong>", shown)
            # Nothing left to pack: no packing slip, and a cookie label he
            # asks for by quantity still does not name the finished order.
            quiet = self._get(f"/admin/print/labels.pdf?batch={OCTOBER_WEEK}{QTY_OFF}")
            self.assertEqual(quiet.status_code, 302)
            cookie_only = self._get(
                f"/admin/print/labels.pdf?batch={OCTOBER_WEEK}"
                "&qty_chocolate_chip=1&qty_macadamia=0&qty_salted_caramel=0"
                "&qty_peanut_butter=0&qty_seasonal=0"
            )
            self.assertEqual(cookie_only.status_code, 200)
            cookie_text = _pdf_text(cookie_only.data)
            self.assertNotIn("OCTOBER PAT", cookie_text)
            self.assertNotIn("SCC-OCT", cookie_text)

    def test_open_earlier_order_is_filed_by_pickup_date_not_stored_batch(self):
        """An earlier order that is not finished still must not join this week."""
        self._add(
            order_number="SCC-ERIN",
            customer_name="Early Erin",
            pickup_day="friday",
            pickup_date="2026-10-23",
            batch_week=THIS_WEEK,
            status="confirmed",
            total_cents=400,
            items=_single("peanut_butter", "White Miso Peanut Butter"),
            subtotal_cents=400,
        )
        self._add(
            order_number="SCC-FRI",
            customer_name="Friday Fran",
            pickup_day="friday",
            pickup_date="2026-12-04",
            batch_week=OCTOBER_WEEK,
            status="confirmed",
            total_cents=400,
            items=_single("macadamia", "Macadamia White Chocolate"),
            subtotal_cents=400,
        )

        with freeze_time(SATURDAY):
            current = self._get("/admin").get_data(as_text=True)
            self.assertNotIn("Early Erin", current)
            self.assertIn("Friday Fran", current)
            self.assertIn("Friday pickups/deliveries (earlier orders)", current)
            self.assertIn("<span>Friday pickups/deliveries (earlier orders)</span><strong>1</strong>", current)

            this_labels = _pdf_text(self._labels(THIS_WEEK))
            self.assertIn("FRIDAY FRAN", this_labels)
            self.assertNotIn("EARLY ERIN", this_labels)

            october = self._get(f"/admin?batch={OCTOBER_WEEK}").get_data(as_text=True)
            self.assertIn("Early Erin", october)
            self.assertNotIn("Friday Fran", october)
            self.assertIn("Friday pickups/deliveries (earlier orders)", october)
            october_labels = _pdf_text(self._labels(OCTOBER_WEEK))
            self.assertIn("EARLY ERIN", october_labels)
            self.assertNotIn("FRIDAY FRAN", october_labels)

    def test_clear_restore_and_status_round_trip(self):
        from db import get_db, get_order_by_number

        self._add(
            order_number="SCC-DONE",
            customer_name="Done Dana",
            pickup_day="saturday",
            pickup_date="2026-12-05",
            batch_week=THIS_WEEK,
            status="picked_up",
            total_cents=2000,
        )
        self._add(
            order_number="SCC-OPEN",
            customer_name="Open Ollie",
            pickup_day="saturday",
            pickup_date="2026-12-05",
            batch_week=THIS_WEEK,
            status="confirmed",
            total_cents=400,
            items=_single("macadamia", "Macadamia White Chocolate"),
            subtotal_cents=400,
        )

        with freeze_time(SATURDAY):
            with get_db() as conn:
                before = conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"]
            self.assertEqual(before, 2)

            first = self._get("/admin")
            html = first.get_data(as_text=True)
            self.assertNotIn("Done Dana", html)
            self.assertIn("Open Ollie", html)
            self.assertIn("Show cleared (1)", html)
            self.assertIn('aria-label="Clear finished orders"', html)
            self.assertIn('action="/admin/orders/clear"', html)
            token = self._token(html)

            missing = self._post("/admin/orders/clear", {"batch": THIS_WEEK})
            self.assertEqual(missing.status_code, 302)
            self.assertFalse((get_order_by_number("SCC-DONE").get("cleared_at") or "").strip())

            cleared = self._post(
                "/admin/orders/clear",
                {"csrf_token": token, "batch": THIS_WEEK},
            )
            self.assertEqual(cleared.status_code, 302)
            self.assertNotIn("show_cleared", cleared.headers["Location"])
            done = get_order_by_number("SCC-DONE")
            self.assertTrue((done.get("cleared_at") or "").strip())
            self.assertEqual(done["status"], "picked_up")
            self.assertEqual(done["customer_name"], "Done Dana")
            open_order = get_order_by_number("SCC-OPEN")
            self.assertFalse((open_order.get("cleared_at") or "").strip())
            with get_db() as conn:
                after = conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"]
            self.assertEqual(after, before)

            working = self._get(cleared.headers["Location"]).get_data(as_text=True)
            self.assertIn("Cleared 1 finished order. Nothing was deleted.", working)
            self.assertNotIn("Done Dana", working)
            self.assertIn("Open Ollie", working)
            self.assertIn("<span>6-packs sold</span><strong>0</strong>", working)

            labels = _pdf_text(self._labels(THIS_WEEK))
            self.assertNotIn("DONE DANA", labels)
            self.assertIn("OPEN OLLIE", labels)
            mini = _pdf_text(self._labels(THIS_WEEK, size="mini", inline="1"))
            self.assertNotIn("DONE DANA", mini)
            self.assertIn("inline", self._get(
                f"/admin/print/labels.pdf?batch={THIS_WEEK}{QTY_OFF}&size=mini&inline=1"
            ).headers["Content-Disposition"].lower())

            shown = self._get(f"/admin?batch={THIS_WEEK}&show_cleared=1").get_data(as_text=True)
            self.assertIn("Done Dana", shown)
            self.assertIn("Open Ollie", shown)
            self.assertIn(">cleared<", shown)
            self.assertIn("Hide cleared", shown)
            self.assertIn('action="/admin/orders/restore"', shown)
            self.assertIn("<span>6-packs sold</span><strong>0</strong>", shown)
            restore_token = self._token(shown)

            restored = self._post(
                "/admin/orders/restore",
                {"csrf_token": restore_token, "batch": THIS_WEEK},
            )
            self.assertEqual(restored.status_code, 302)
            self.assertIn("show_cleared=1", restored.headers["Location"])
            self.assertFalse((get_order_by_number("SCC-DONE").get("cleared_at") or "").strip())
            with get_db() as conn:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"],
                    before,
                )

            # Still finished, so the working list keeps it hidden.
            quiet = self._get(f"/admin?batch={THIS_WEEK}").get_data(as_text=True)
            self.assertNotIn("Done Dana", quiet)
            still = self._get(f"/admin?batch={THIS_WEEK}&show_cleared=1")
            still_html = still.get_data(as_text=True)
            self.assertIn("Done Dana", still_html)
            self.assertNotIn(">cleared<", still_html)

            # Setting an open status brings it back onto the list and the labels.
            status_token = self._token(still_html)
            done_id = get_order_by_number("SCC-DONE")["id"]
            updated = self._post(
                f"/admin/order/{done_id}/status",
                {
                    "csrf_token": status_token,
                    "batch": THIS_WEEK,
                    "status": "baked",
                    "show_cleared": "1",
                },
            )
            self.assertEqual(updated.status_code, 302)
            self.assertEqual(get_order_by_number("SCC-DONE")["status"], "baked")
            back = self._get(f"/admin?batch={THIS_WEEK}").get_data(as_text=True)
            self.assertIn("Done Dana", back)
            self.assertIn("<span>6-packs sold</span><strong>1</strong>", back)
            packed = _pdf_text(self._labels(THIS_WEEK))
            self.assertIn("DONE DANA", packed)
            self.assertIn("OPEN OLLIE", packed)

            blocked = self._get("/admin/orders/clear")
            self.assertEqual(blocked.status_code, 405)

    def test_startup_adds_nullable_cleared_at_and_keeps_the_row(self):
        from db import get_order_by_number, init_db

        legacy = Path(self.tmp.name) / "legacy.db"
        conn = sqlite3.connect(legacy)
        conn.execute(
            """
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                customer_name TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                fulfillment TEXT NOT NULL,
                address TEXT,
                notes TEXT,
                items_json TEXT NOT NULL,
                subtotal_cents INTEGER NOT NULL,
                delivery_fee_cents INTEGER NOT NULL DEFAULT 0,
                total_cents INTEGER NOT NULL,
                payment_method TEXT NOT NULL,
                payment_status TEXT NOT NULL,
                stripe_session_id TEXT,
                batch_week TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'new'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO orders (
                order_number, created_at, customer_name, customer_email, customer_phone,
                fulfillment, items_json, subtotal_cents, delivery_fee_cents, total_cents,
                payment_method, payment_status, batch_week, status
            ) VALUES (
                'SCC-LEGACY', '2026-10-20T12:00:00', 'October Pat', 'pat@example.com',
                '512-555-0100', 'pickup', '[]', 2000, 0, 2000, 'stripe', 'paid',
                '2026-10-19', 'picked_up'
            )
            """
        )
        conn.commit()
        conn.close()

        with patch.object(Config, "DATABASE_PATH", str(legacy)):
            init_db()
            with sqlite3.connect(legacy) as check:
                info = check.execute("PRAGMA table_info(orders)").fetchall()
            # PRAGMA columns: cid, name, type, notnull, dflt_value, pk
            columns = {row[1]: row for row in info}
            self.assertIn("cleared_at", columns)
            self.assertEqual(columns["cleared_at"][3], 0)
            kept = get_order_by_number("SCC-LEGACY")
            self.assertIsNotNone(kept)
            self.assertEqual(kept["customer_name"], "October Pat")
            self.assertEqual(kept["status"], "picked_up")
            self.assertEqual(kept["total_cents"], 2000)
            self.assertFalse(kept.get("cleared_at"))
            with sqlite3.connect(legacy) as check:
                self.assertEqual(
                    check.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
                    1,
                )


if __name__ == "__main__":
    unittest.main()
