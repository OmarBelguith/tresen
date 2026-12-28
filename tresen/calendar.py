"""Which appointment times are free. Plain code: the model never works out a time itself."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
STEP = timedelta(minutes=30)
HORIZON_DAYS = 90


class BadHours(ValueError):
    pass


def check_hours(hours: dict) -> dict:
    """{"mon": [["09:00", "12:00"], ["13:00", "17:00"]], ...}. Days left out are closed."""
    for day, spans in hours.items():
        if day not in DAYS:
            raise BadHours(f"Unknown day: {day}")
        last = ""
        for span in spans:
            try:
                start, end = (time.fromisoformat(s).strftime("%H:%M") for s in span)
            except (ValueError, TypeError) as exc:
                raise BadHours("Write opening hours as 09:00 to 17:00.") from exc
            if [start, end] != list(span) or not last <= start < end:
                raise BadHours("Opening hours must be in order and must not overlap.")
            last = end
    return hours


def check_closed(days: list[str]) -> list[str]:
    try:
        return sorted({date.fromisoformat(d).isoformat() for d in days})
    except ValueError as exc:
        raise BadHours("Write closed days as 2027-01-31.") from exc


def free_slots(company: dict, minutes: int, busy: list[tuple[datetime, datetime]], first: date, last: date, now: datetime) -> list[datetime]:
    """Free start times from `first` to `last`, in the company's own time zone."""
    zone = ZoneInfo(company["timezone"])
    earliest = now + timedelta(hours=company["notice_hours"])
    first = max(first, now.astimezone(zone).date())
    last = min(last, now.astimezone(zone).date() + timedelta(days=HORIZON_DAYS))
    length, free = timedelta(minutes=minutes), []
    day = first
    while day <= last:
        spans = [] if day.isoformat() in company["closed"] else company["hours"].get(DAYS[day.weekday()], [])
        for opens, closes in spans:
            at, end = (datetime.combine(day, time.fromisoformat(s)) for s in (opens, closes))
            while at + length <= end:
                start = at.replace(tzinfo=zone).astimezone(UTC)
                exists = start.astimezone(zone).replace(tzinfo=None) == at  # not in the hour that a clock change skips
                if exists and start >= earliest and _most_at_once(busy, start, start + length) < company["parallel"]:
                    free.append(start.astimezone(zone))
                at += STEP
        day += timedelta(days=1)
    return free


def _most_at_once(busy: list[tuple[datetime, datetime]], start: datetime, end: datetime) -> int:
    inside = [(s, e) for s, e in busy if s < end and e > start]
    return max((sum(s <= at < e for s, e in inside) for at in [start, *(s for s, _ in inside if s > start)]), default=0)
