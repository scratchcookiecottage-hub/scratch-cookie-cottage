"""
Sunday delivery scheduling with a weekly Wednesday cutoff (America/Chicago by default).

Scratch Cookie Cottage takes orders for one thing only: local delivery on Sundays.
There is no farmers market pickup, no cottage pickup, and no Saturday (or other
day) delivery. Every Sunday is a delivery Sunday, rolling forward with no fixed
end date.

Cutoff: a Sunday can be ordered until the Wednesday 11:59 PM local time before it
(Config.CUTOFF_*). Orders placed Sun Dec 20 through Wed Dec 23, 2026 are delivered
Sun Dec 27; from Thu Dec 24 the next delivery Sunday is Jan 3, 2027.

A Sunday shares the Monday batch key with that weekend's Saturday (Python's
weekday() treats Sunday as the end of the week), so the admin batch week of an
order is the Monday of its delivery Sunday.

Config.MARKET_SUNDAY_DATES no longer controls ordering. is_market_sunday() and
market_sunday_dates() stay only so older market-pickup orders keep showing as
Market on packing labels and /success.
"""

from datetime import date, datetime, timedelta
from typing import Any, Optional

import pytz

from config import Config

# Sunday=6. Deliveries are on Sundays only.
DELIVERY_WEEKDAY = 6
MARKET_WEEKDAY = 6
# The only fulfillment choice for new orders (stored as "delivery", see app.py).
DELIVERY_FULFILLMENT = "delivery"
# Legacy value from market-pickup-only ordering; no longer offered.
MARKET_FULFILLMENT = "market"


def market_sunday_dates() -> list[date]:
    """Market Sundays (Config.MARKET_SUNDAY_DATES), sorted.

    Entries that are not valid ISO dates, or are not Sundays, are ignored.
    """
    out: set[date] = set()
    for raw in Config.MARKET_SUNDAY_DATES or []:
        try:
            d = date.fromisoformat(str(raw).strip())
        except ValueError:
            continue
        if d.weekday() == MARKET_WEEKDAY:
            out.add(d)
    return sorted(out)


def is_market_sunday(d: date) -> bool:
    """Is this date a market day? Past dates still count."""
    return d in market_sunday_dates()


def upcoming_market_sundays(at: Optional[datetime] = None) -> list[date]:
    """Legacy market Sundays that have not passed yet (today counts)."""
    now = at.astimezone(_tz()) if at else now_local()
    return [d for d in market_sunday_dates() if d >= now.date()]


def next_open_delivery_date(at: Optional[datetime] = None) -> date:
    """Earliest Sunday still open for delivery orders (rolling, always exists)."""
    now = at.astimezone(_tz()) if at else now_local()
    d = now.date()
    for _ in range(22):
        if d.weekday() == DELIVERY_WEEKDAY and is_pickup_date_available(d, now)[0]:
            return d
        d += timedelta(days=1)
    raise RuntimeError("no open delivery Sunday found")  # pragma: no cover


def market_dates_label(
    at: Optional[datetime] = None, joiner: str = "and"
) -> str:
    """'Sundays Dec 6, 13, and 20' for the upcoming market Sundays ('' if none).

    joiner="&" gives 'Sundays Dec 6, 13 & 20' (the /links wording).
    """
    dates = upcoming_market_sundays(at)
    if not dates:
        return ""
    parts = []
    prev_month = None
    for d in dates:
        if d.month == prev_month:
            parts.append(str(d.day))
        else:
            parts.append(f"{d.strftime('%b')} {d.day}")
        prev_month = d.month
    if len(parts) == 1:
        return f"Sunday {parts[0]}"
    if len(parts) == 2:
        return f"Sundays {parts[0]} {joiner} {parts[1]}"
    head = ", ".join(parts[:-1])
    sep = f", {joiner} " if joiner == "and" else f" {joiner} "
    return f"Sundays {head}{sep}{parts[-1]}"


def market_active(at: Optional[datetime] = None) -> bool:
    """Always False: there are no more farmers markets for the rest of 2026."""
    return False


def fulfillment_options(d: date) -> tuple[str, ...]:
    """Fulfillment choices for a date: Sunday delivery only, else none."""
    if d.weekday() == DELIVERY_WEEKDAY:
        return (DELIVERY_FULFILLMENT,)
    return ()


def now_local() -> datetime:
    return datetime.now(pytz.timezone(Config.TIMEZONE))


def _tz():
    return pytz.timezone(Config.TIMEZONE)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_cutoff_end(monday: date) -> datetime:
    """Last instant orders may select the delivery Sunday of the week starting at monday."""
    cut_day = monday + timedelta(days=Config.CUTOFF_WEEKDAY)
    naive = datetime(
        cut_day.year,
        cut_day.month,
        cut_day.day,
        Config.CUTOFF_HOUR,
        Config.CUTOFF_MINUTE,
        59,
        999999,
    )
    return _tz().localize(naive)


def is_pickup_date_available(
    pickup: date, at: Optional[datetime] = None
) -> tuple[bool, str]:
    """
    Returns (available, reason_if_not).
    Only a Sunday can be chosen, and only until its Wednesday cutoff. Any other
    day (every Saturday included) is not available.
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()

    if pickup.weekday() != DELIVERY_WEEKDAY:
        return False, (
            "We deliver on Sundays only. Please choose a Sunday delivery date."
        )

    if pickup < today:
        return False, "That date has already passed."

    monday = monday_of(pickup)
    cutoff = week_cutoff_end(monday)
    if now > cutoff:
        return False, (
            f"Orders for that Sunday closed {cutoff_display()} — "
            f"please choose a later Sunday."
        )

    return True, ""


def batch_week_from_pickup_date(pickup: date | str) -> str:
    """Monday ISO date for the week of the chosen pickup (admin batch key)."""
    if isinstance(pickup, str):
        pickup = date.fromisoformat(pickup)
    return monday_of(pickup).isoformat()


def current_batch_week(at: Optional[datetime] = None) -> str:
    """
    Batch (Monday key) of the next Sunday customers can still order for.

    After the Wednesday cutoff this moves to the following Sunday. The kitchen
    is still packing the weekend that just locked; that key is
    fulfillment_batch_week(), not this one.
    """
    now = at.astimezone(_tz()) if at else now_local()
    return batch_week_from_pickup_date(next_open_delivery_date(now))


def fulfillment_batch_week(at: Optional[datetime] = None) -> str:
    """Monday key of the weekend currently being packed.

    This calendar week's Monday, from Monday through Sunday. Packing
    does not jump ahead when the Wednesday order cutoff closes same-week
    ordering. current_batch_week() does, so the admin list must not use it
    as the default or Thursday–Sunday prints the following weekend.
    """
    now = at.astimezone(_tz()) if at else now_local()
    return monday_of(now.date()).isoformat()


def effective_batch_week(batch_week: str, pickup_date: str = "") -> str:
    """Batch an order belongs to.

    A stored pickup date is the source of truth: the order files to the
    Monday of that date, even when batch_week was saved as some other
    week. That keeps an earlier Friday (or any earlier pickup) out of a
    later week's list and print set, whatever its status is. Legacy rows
    with an empty pickup date stay on the stored key.
    """
    raw = (pickup_date or "").strip()
    if raw:
        try:
            pickup = date.fromisoformat(raw[:10])
        except ValueError:
            pickup = None
        if pickup is not None:
            return batch_week_from_pickup_date(pickup)
    return (batch_week or "").strip()


def batch_week_label(batch_week: str) -> str:
    """Human label: Weekend of Month Day, Year (Saturday after Monday key)."""
    try:
        monday = datetime.strptime(batch_week, "%Y-%m-%d")
        saturday = monday + timedelta(days=5)
        return f"Weekend of {saturday.strftime('%B %d, %Y')}"
    except ValueError:
        return batch_week


def batch_pickup_dates(batch_week: str) -> dict[str, str]:
    """Saturday and Sunday labels for a batch week, plus legacy Friday.

    Sunday is the day after that week's Saturday, so it stays on the same
    Monday key. Friday labels remain so older orders still render.
    """
    try:
        monday = datetime.strptime(batch_week, "%Y-%m-%d")
        friday = monday + timedelta(days=4)
        saturday = monday + timedelta(days=5)
        sunday = monday + timedelta(days=6)
        return {
            "friday": friday.strftime("%A, %B %d"),
            "saturday": saturday.strftime("%A, %B %d"),
            "sunday": sunday.strftime("%A, %B %d"),
            "friday_short": friday.strftime("%b %d"),
            "saturday_short": saturday.strftime("%b %d"),
            "sunday_short": sunday.strftime("%b %d"),
            "friday_iso": friday.strftime("%Y-%m-%d"),
            "saturday_iso": saturday.strftime("%Y-%m-%d"),
            "sunday_iso": sunday.strftime("%Y-%m-%d"),
        }
    except ValueError:
        return {
            "friday": "Friday",
            "saturday": "Saturday",
            "sunday": "Sunday",
            "friday_short": "Friday",
            "saturday_short": "Saturday",
            "sunday_short": "Sunday",
            "friday_iso": "",
            "saturday_iso": "",
            "sunday_iso": "",
        }


def list_pickup_slots(
    weeks_ahead: Optional[int] = None, at: Optional[datetime] = None
) -> list[dict[str, Any]]:
    """
    Upcoming Sundays (not past, inside the booking horizon).
    Each: {date, weekday, label, available, reason, batch_week, is_same_week,
    market, delivery_ok}. market is always False and delivery_ok always True
    (kept so older readers of /api/window keep working). Locked Sundays (past
    their cutoff) stay in the list with available=False so the page can show
    them greyed out.
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    weeks = weeks_ahead if weeks_ahead is not None else Config.PICKUP_WEEKS_AHEAD
    this_monday = monday_of(today)
    end = this_monday + timedelta(weeks=weeks, days=6)  # last Sunday in range

    slots: list[dict[str, Any]] = []
    d = today
    while d <= end:
        if d.weekday() == DELIVERY_WEEKDAY:
            available, reason = is_pickup_date_available(d, now)
            slots.append(
                {
                    "date": d.isoformat(),
                    "weekday": "sunday",
                    "label": d.strftime("%A, %B %d, %Y"),
                    "short_label": d.strftime("%b %d"),
                    "day_num": d.day,
                    "month": d.month,
                    "year": d.year,
                    "available": available,
                    "reason": reason,
                    "batch_week": batch_week_from_pickup_date(d),
                    "is_same_week": monday_of(d) == this_monday,
                    "market": False,
                    "delivery_ok": True,
                }
            )
        d += timedelta(days=1)
    return slots


def same_week_status(at: Optional[datetime] = None) -> dict[str, Any]:
    """Messaging for this calendar week's Sunday and the next open delivery Sunday."""
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    monday = monday_of(today)
    saturday = monday + timedelta(days=5)
    sunday = monday + timedelta(days=6)
    cutoff = week_cutoff_end(monday)
    sun_ok, _ = is_pickup_date_available(sunday, now)

    nxt = next_open_delivery_date(now)
    nxt_label = f"{nxt.strftime('%A, %B')} {nxt.day}"
    if sun_ok:
        msg = (
            f"Order anytime for Sunday delivery. Orders for this Sunday "
            f"({sunday.strftime('%B')} {sunday.day}) close "
            f"{cutoff_display()} Central."
        )
    else:
        msg = (
            f"Order anytime for Sunday delivery. The next delivery Sunday you "
            f"can order for is {nxt_label}."
        )

    return {
        "same_week_open": sun_ok,
        "message": msg,
        "cutoff": cutoff.isoformat(),
        "saturday": saturday.isoformat(),
        "sunday": sunday.isoformat(),
        "next_open_date": nxt.isoformat(),
        "market_dates_coming_soon": False,
    }


def window_status(at: Optional[datetime] = None) -> tuple[bool, str]:
    """
    Compatibility helper. Cookie ordering is always open (rolling Sundays).
    """
    status = same_week_status(at)
    return True, status["message"]


def is_order_window_open(at: Optional[datetime] = None) -> bool:
    """Orders are always accepted for an upcoming Sunday."""
    return True


def cutoff_display() -> str:
    h = Config.CUTOFF_HOUR
    m = Config.CUTOFF_MINUTE
    days = [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
    ]
    return f"{days[Config.CUTOFF_WEEKDAY]} {_time_label(h, m)}"


def format_pickup_date(iso: str) -> str:
    try:
        d = date.fromisoformat(iso)
        return d.strftime("%A, %B %d, %Y")
    except ValueError:
        return iso or "—"


def _time_label(h: int, m: int) -> str:
    ampm = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {ampm}"
