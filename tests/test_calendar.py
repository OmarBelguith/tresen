from datetime import UTC, date, datetime, timedelta

import pytest

from tresen.calendar import BadHours, check_hours, free_slots

NOW = datetime(2027, 1, 1, tzinfo=UTC)
SHOP = {"timezone": "Europe/Berlin", "notice_hours": 0, "parallel": 1, "closed": ["2027-01-19"], "hours": {"tue": [["09:00", "11:00"]], "sun": [["00:00", "05:00"]]}}
TUESDAY = date(2027, 1, 12)


def times(company=SHOP, minutes=60, busy=(), day=TUESDAY, now=NOW):
    return [f"{t:%H:%M}" for t in free_slots(company, minutes, list(busy), day, day, now)]


def at(hour, minute=0):  # Hamburg winter time
    return datetime(2027, 1, 12, hour - 1, minute, tzinfo=UTC)


def test_the_last_slot_ends_when_the_shop_closes():
    assert times() == ["09:00", "09:30", "10:00"]


def test_closed_days_have_no_slots():
    assert times(day=date(2027, 1, 13)) == []


def test_holidays_are_closed():
    assert times(day=date(2027, 1, 19)) == [] and times(day=date(2027, 1, 26)) != []


def test_a_booking_blocks_what_it_touches_and_nothing_else():
    assert times(busy=[(at(9), at(10))]) == ["10:00"]


def test_two_at_a_time_counts_the_busiest_moment():
    company = {**SHOP, "parallel": 2}
    assert times(company, busy=[(at(9), at(9, 30)), (at(9, 30), at(10))]) == ["09:00", "09:30", "10:00"]
    assert times(company, busy=[(at(9), at(10)), (at(9), at(10))]) == ["10:00"]


def test_notice_is_kept():
    assert times({**SHOP, "notice_hours": 2}, now=at(8)) == ["10:00"]


def test_clock_changes():
    spring = free_slots(SHOP, 30, [], date(2027, 3, 28), date(2027, 3, 28), NOW)
    assert "02:00" not in [f"{t:%H:%M}" for t in spring] and "03:00" in [f"{t:%H:%M}" for t in spring]
    real = [t.astimezone(UTC) for t in spring]
    assert all(b - a == timedelta(minutes=30) for a, b in zip(real, real[1:]))


def test_no_booking_far_in_the_future():
    assert times(day=date(2027, 6, 1)) == []


@pytest.mark.parametrize("hours", [{"mon": [["17:00", "09:00"]]}, {"mon": [["9", "17"]]}, {"mon": [["09:00"]]}, {"xyz": []}, {"mon": [["09:00", "12:00"], ["11:00", "13:00"]]}])
def test_bad_hours_are_refused(hours):
    with pytest.raises(BadHours):
        check_hours(hours)
