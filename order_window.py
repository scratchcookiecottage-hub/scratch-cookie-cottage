"""
Market pickup scheduling with a weekly Wednesday cutoff (America/Chicago by default).

Scratch Cookie Cottage takes orders for one thing only: pickup at the Triangle
Farmers Market on the Sundays listed in Config.MARKET_SUNDAY_DATES. There is no
cottage pickup and no local delivery, and no other date can be chosen.

Cutoff: a market Sunday can be ordered until the Wednesday 11:59 PM local time
before it (Config.CUTOFF_*). Orders placed by Wed Dec 9 are picked up Sun Dec 13;
from Thursday Dec 10 the next open date is Sun Dec 20. After the last listed
date nothing is open: ordering is closed ("next market dates coming soon")
until Config.MARKET_SUNDAY_DATES is extended.

A Sunday shares the Monday batch key with that weekend's Saturday (Python's
weekday() treats Sunday as the end of the week), so the admin batch week of an
order is the Monday of its market Sunday.
"""

from datetime import date, datetime, timedelta
from typing import Any, Optional

import pytz

from config import Config

# Sunday=6. Market days are Sundays only.
MARKET_WEEKDAY = 6
# The only fulfillment choice. Stored on new orders as plain "pickup" (see app.py).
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
    """Market Sundays that have not passed yet (today counts)."""
    now = at.astimezone(_tz()) if at else now_local()
    return [d for d in market_sunday_dates() if d >= now.date()]


def open_market_dates(at: Optional[datetime] = None) -> list[date]:
    """Market Sundays customers can still order for (not past, before cutoff)."""
    now = at.astimezone(_tz()) if at else now_local()
    return [d for d in upcoming_market_sundays(now) if is_pickup_date_available(d, now)[0]]


def next_open_market_date(at: Optional[datetime] = None) -> Optional[date]:
    """Earliest market Sunday still open for orders, or None."""
    dates = open_market_dates(at)
    return dates[0] if dates else None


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
    """True while at least one market Sunday is still ahead."""
    return bool(upcoming_market_sundays(at))


def fulfillment_options(d: date) -> tuple[str, ...]:
    """Fulfillment choices for a date: market pickup on a market Sunday, else none."""
    if is_market_sunday(d):
        return (MARKET_FULFILLMENT,)
    return ()


def now_local() -> datetime:
    return datetime.now(pytz.timezone(Config.TIMEZONE))


def _tz():
    return pytz.timezone(Config.TIMEZONE)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_cutoff_end(monday: date) -> datetime:
    """Last instant orders may select the market Sunday of the week starting at monday."""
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
    Only a listed market Sunday can be chosen, and only until its Wednesday
    cutoff. Any other date (including every Saturday and unlisted Sunday, and
    everything after the last listed market date) is not available.
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()

    if not is_market_sunday(pickup):
        return False, (
            "We only take orders for pickup at the Triangle Farmers Market. "
            "Please choose one of the listed market Sundays."
        )

    if pickup < today:
        return False, "That date has already passed."

    monday = monday_of(pickup)
    cutoff = week_cutoff_end(monday)
    if now > cutoff:
        return False, (
            f"Orders for that market closed {cutoff_display()} — "
            f"please choose a later market date."
        )

    return True, ""


def batch_week_from_pickup_date(pickup: date | str) -> str:
    """Monday ISO date for the week of the chosen pickup (admin batch key)."""
    if isinstance(pickup, str):
        pickup = date.fromisoformat(pickup)
    return monday_of(pickup).isoformat()


def current_batch_week(at: Optional[datetime] = None) -> str:
    """
    Batch (Monday key) of the next market Sunday customers can still order for.

    After the Wednesday cutoff this moves to the following market. The kitchen
    is still packing the weekend that just locked; that key is
    fulfillment_batch_week(), not this one. With no open market date this falls
    back to this calendar week's Monday.
    """
    now = at.astimezone(_tz()) if at else now_local()
    nxt = next_open_market_date(now)
    if nxt is not None:
        return batch_week_from_pickup_date(nxt)
    return monday_of(now.date()).isoformat()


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
    Upcoming market Sundays (not past, inside the booking horizon).
    Each: {date, weekday, label, available, reason, batch_week, is_same_week,
    market, delivery_ok}. `delivery_ok` is always False (kept so older readers
    of /api/window keep working). Locked dates (past their cutoff) stay in the
    list with available=False so the page can show them greyed out.
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    weeks = weeks_ahead if weeks_ahead is not None else Config.PICKUP_WEEKS_AHEAD
    this_monday = monday_of(today)
    end = this_monday + timedelta(weeks=weeks, days=6)  # last Sunday in range

    slots: list[dict[str, Any]] = []
    for d in upcoming_market_sundays(now):
        if d > end:
            continue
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
                "market": True,
                "delivery_ok": False,
            }
        )
    return slots


def same_week_status(at: Optional[datetime] = None) -> dict[str, Any]:
    """Messaging for this calendar week's market Sunday and the next open market."""
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    monday = monday_of(today)
    saturday = monday + timedelta(days=5)
    sunday = monday + timedelta(days=6)
    cutoff = week_cutoff_end(monday)
    sun_ok, _ = is_pickup_date_available(sunday, now)
    sun_is_market = is_market_sunday(sunday)

    nxt = next_open_market_date(now)
    if nxt is not None:
        nxt_label = f"{nxt.strftime('%A, %B')} {nxt.day}"
    if sun_ok:
        msg = (
            f"Order anytime for market pickup. Orders for this Sunday’s market "
            f"({sunday.strftime('%B')} {sunday.day}) close "
            f"{cutoff_display()} Central."
        )
    elif nxt is not None:
        if sun_is_market:
            msg = (
                f"Orders for this Sunday’s market closed {cutoff_display()} "
                f"Central. The next market pickup you can order for is "
                f"{nxt_label}."
            )
        else:
            msg = (
                f"Order anytime for market pickup. The next market pickup you "
                f"can order for is {nxt_label}."
            )
    else:
        msg = (
            "Next market dates are coming soon. Check back here or follow us "
            "on Instagram for the next Triangle Farmers Market dates."
        )

    return {
        "same_week_open": sun_ok,
        "message": msg,
        "cutoff": cutoff.isoformat(),
        "saturday": saturday.isoformat(),
        "sunday": sunday.isoformat(),
        "next_open_date": nxt.isoformat() if nxt else "",
        "market_dates_coming_soon": nxt is None,
    }


def window_status(at: Optional[datetime] = None) -> tuple[bool, str]:
    """
    Compatibility helper. Returns (any market date open, message).
    """
    status = same_week_status(at)
    return bool(status["next_open_date"]), status["message"]


def is_order_window_open(at: Optional[datetime] = None) -> bool:
    """True while at least one listed market Sunday can still be ordered for."""
    return next_open_market_date(at) is not None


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
