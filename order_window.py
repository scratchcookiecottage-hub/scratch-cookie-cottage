"""
Pickup scheduling with a weekly Wednesday cutoff (America/Chicago by default).

Cookie orders are accepted any day. Customers pick a future Saturday or Sunday.
Same-week Sat/Sun stay available only until Wednesday 11:59 PM local.
After that cutoff, those dates are locked; next week (and further) remain open.

Saturday and regular Sundays are cottage pickup or local delivery (Sundays are
on by default, Config.SUNDAY_PICKUP_ENABLED). The Sundays listed in
Config.MARKET_SUNDAY_DATES override that: market pickup only at the Triangle
Farmers Market, no cottage pickup and no delivery. A Sunday shares the Monday
batch key with that weekend's Saturday (Python's weekday() treats Sunday as the
end of the week), so the cutoff is the same instant for both.
"""

from datetime import date, datetime, timedelta
from typing import Any, Optional

import pytz

from config import Config

# Saturday=5, Sunday=6. Friday (4) is no longer offered.
ALLOWED_PICKUP_WEEKDAYS = (5, 6)
# Used while Config.SUNDAY_PICKUP_ENABLED is False (the Nov 14 Sunday pause).
SATURDAY_ONLY_PICKUP_WEEKDAYS = (5,)


def sunday_pickup_enabled() -> bool:
    """Sundays are offered (False = the Nov 14 pause: Saturdays only)."""
    return bool(Config.SUNDAY_PICKUP_ENABLED)


def market_sunday_dates() -> list[date]:
    """Market Sundays (Config.MARKET_SUNDAY_DATES), sorted; [] while paused.

    Entries that are not valid ISO dates, or are not Sundays, are ignored.
    """
    if not sunday_pickup_enabled():
        return []
    out: set[date] = set()
    for raw in Config.MARKET_SUNDAY_DATES or []:
        try:
            d = date.fromisoformat(str(raw).strip())
        except ValueError:
            continue
        if d.weekday() == 6:
            out.add(d)
    return sorted(out)


def is_market_sunday(d: date) -> bool:
    """Is this date a market day (market pickup only)? Past dates still count."""
    return d in market_sunday_dates()


def upcoming_market_sundays(at: Optional[datetime] = None) -> list[date]:
    """Market Sundays that have not passed yet (today counts)."""
    now = at.astimezone(_tz()) if at else now_local()
    return [d for d in market_sunday_dates() if d >= now.date()]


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
    """Fulfillment choices for a date: market pickup only on market Sundays,
    otherwise cottage pickup or local delivery."""
    if is_market_sunday(d):
        return ("market",)
    return ("pickup", "delivery")


def allowed_pickup_weekdays(at: Optional[datetime] = None) -> tuple[int, ...]:
    """Weekdays customers may pick right now (Saturday only while paused)."""
    if sunday_pickup_enabled():
        return ALLOWED_PICKUP_WEEKDAYS
    return SATURDAY_ONLY_PICKUP_WEEKDAYS


def now_local() -> datetime:
    return datetime.now(pytz.timezone(Config.TIMEZONE))


def _tz():
    return pytz.timezone(Config.TIMEZONE)


def monday_of(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_cutoff_end(monday: date) -> datetime:
    """Last instant orders may select Sat/Sun of the week starting at monday."""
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
    Only Saturdays and Sundays can be selected (Saturdays only while Sunday
    pickup is paused). Whether a date allows cottage pickup, delivery, or market
    pickup is decided by fulfillment_options().
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()

    wd = pickup.weekday()
    if wd not in allowed_pickup_weekdays(now):
        if sunday_pickup_enabled():
            return False, "Pickup is only available on Saturdays and Sundays."
        return False, "Pickup is only available on Saturdays."

    if pickup < today:
        return False, "That date has already passed."

    monday = monday_of(pickup)
    cutoff = week_cutoff_end(monday)
    if now > cutoff:
        return False, (
            f"Same-week cutoff was {cutoff_display()} — "
            f"please choose a later weekend."
        )

    return True, ""


def batch_week_from_pickup_date(pickup: date | str) -> str:
    """Monday ISO date for the week of the chosen pickup (admin batch key)."""
    if isinstance(pickup, str):
        pickup = date.fromisoformat(pickup)
    return monday_of(pickup).isoformat()


def current_batch_week(at: Optional[datetime] = None) -> str:
    """
    Next weekend customers can still order for.
    (Earliest week whose Sat/Sun are still available.)

    After the Wednesday cutoff this moves to the following weekend.
    The kitchen is still packing the weekend that just locked; that
    key is fulfillment_batch_week(), not this one.
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    # Walk forward up to 3 weeks to find first available Sat or Sun
    for i in range(21):
        d = today + timedelta(days=i)
        if d.weekday() in allowed_pickup_weekdays(now):
            ok, _ = is_pickup_date_available(d, now)
            if ok:
                return batch_week_from_pickup_date(d)
    return monday_of(today).isoformat()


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
    Upcoming Saturday/Sunday slots for the calendar.
    Each: {date, weekday, label, available, reason, batch_week, is_same_week}
    """
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    weeks = weeks_ahead if weeks_ahead is not None else Config.PICKUP_WEEKS_AHEAD
    this_monday = monday_of(today)

    slots: list[dict[str, Any]] = []
    # Cover from this week's Saturday through weeks_ahead weekends
    start = this_monday + timedelta(days=5)  # this Saturday
    end = this_monday + timedelta(weeks=weeks, days=6)  # last Sunday

    d = start
    allowed = allowed_pickup_weekdays(now)
    while d <= end:
        if d.weekday() in allowed:
            available, reason = is_pickup_date_available(d, now)
            weekday = "saturday" if d.weekday() == 5 else "sunday"
            slots.append(
                {
                    "date": d.isoformat(),
                    "weekday": weekday,
                    "label": d.strftime("%A, %B %d, %Y"),
                    "short_label": d.strftime("%b %d"),
                    "day_num": d.day,
                    "month": d.month,
                    "year": d.year,
                    "available": available,
                    "reason": reason,
                    "batch_week": batch_week_from_pickup_date(d),
                    "is_same_week": monday_of(d) == this_monday,
                    "market": is_market_sunday(d),
                    "delivery_ok": not is_market_sunday(d),
                }
            )
        d += timedelta(days=1)

    return slots


def same_week_status(at: Optional[datetime] = None) -> dict[str, Any]:
    """Messaging for the current calendar week’s Sat/Sun."""
    now = at.astimezone(_tz()) if at else now_local()
    today = now.date()
    monday = monday_of(today)
    saturday = monday + timedelta(days=5)
    sunday = monday + timedelta(days=6)
    cutoff = week_cutoff_end(monday)
    sat_ok, _ = is_pickup_date_available(saturday, now)
    sun_ok, _ = is_pickup_date_available(sunday, now)
    open_same = sat_ok or sun_ok

    tz_name = Config.TIMEZONE.split('/')[-1]
    if not sunday_pickup_enabled():
        if open_same:
            msg = (
                f"Order anytime. Same-weekend Saturday pickup is available "
                f"through {cutoff_display()} ({tz_name})."
            )
        else:
            msg = (
                f"Same-weekend pickup has closed (cutoff was {cutoff_display()}). "
                f"You can still order for a future Saturday."
            )
    elif open_same:
        msg = (
            f"Order anytime. Same-weekend pickup (Sat/Sun) is available "
            f"through {cutoff_display()} ({tz_name})."
        )
    else:
        msg = (
            f"Same-weekend pickup has closed (cutoff was {cutoff_display()}). "
            f"You can still order for a future Saturday or Sunday."
        )

    return {
        "same_week_open": open_same,
        "message": msg,
        "cutoff": cutoff.isoformat(),
        "saturday": saturday.isoformat(),
        "sunday": sunday.isoformat(),
    }


def window_status(at: Optional[datetime] = None) -> tuple[bool, str]:
    """
    Compatibility helper. Cookie ordering is always open.
    Message explains same-week pickup availability.
    """
    status = same_week_status(at)
    return True, status["message"]


def is_order_window_open(at: Optional[datetime] = None) -> bool:
    """Orders are always accepted."""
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
