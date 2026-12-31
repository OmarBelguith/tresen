"""Days that a text names, in English, German and French, so that code can compare them with the calendar."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date, timedelta

_WEEKDAYS = {name: number for number, names in enumerate((
    "monday mon montag lundi", "tuesday tues tue dienstag mardi", "wednesday wed mittwoch mercredi", "thursday thurs thur thu donnerstag jeudi",
    "friday fri freitag vendredi", "saturday sat samstag sonnabend samedi", "sunday sun sonntag dimanche")) for name in names.split()}
_MONTHS = {name: number for number, names in enumerate((
    "january jan januar janvier", "february feb februar février", "march mar märz mars", "april apr avril", "may mai", "june jun juni juin", "july jul juli juillet",
    "august aug août", "september sept sep septembre", "october oct oktober okt octobre", "november nov novembre", "december dec dezember dez décembre"), 1) for name in names.split()}


def _any(names: dict[str, int]) -> str:
    return "|".join(sorted(names, key=len, reverse=True))


WEEKDAY = rf"\b(?:{_any(_WEEKDAYS)})s?\b"
_DATE = (rf"(?:(?P<y>\d{{4}})-(?P<m>\d\d)-(?P<d>\d\d)|(?P<month>{_any(_MONTHS)})\b\.? (?P<day>\d\d?)(?:st|nd|rd|th)?\b(?![:.]\d)|(?P<day2>\d\d?)(?:st|nd|rd|th|er|\.)? (?:of )?(?P<month2>{_any(_MONTHS)})\b"
         r"|(?P<day3>\d\d?)\.(?P<m3>\d\d?)\.)")
_NAMED = re.compile(rf"\b(?P<weekday>{_any(_WEEKDAYS)})\b(?:(?<=\b[a-z]{{3}})\.|(?<=\b[a-z]{{4}})\.)?,? (?:the |den |dem |le )?{_DATE}(?!,? ?(?:and|or|to|und|oder|bis|et|ou|au|&|-|–) ?\d)", re.I)
_ON = re.compile(rf"\b{_DATE}", re.I)
_BARE = re.compile(rf"\b({_any(_WEEKDAYS)})s?\b", re.I)


def _date(m: re.Match, today: date) -> date | None:
    """Without a year, the one closest to today is meant."""
    if m["y"]:
        years, month, day = [int(m["y"])], int(m["m"]), int(m["d"])
    else:
        years = [today.year - 1, today.year, today.year + 1]
        name = m["month"] or m["month2"]
        month, day = _MONTHS[name.casefold()] if name else int(m["m3"]), int(m["day"] or m["day2"] or m["day3"])
    found = []
    for year in years:
        try:
            found.append(date(year, month, day))
        except ValueError:
            continue
    return min(found, key=lambda x: abs(x - today), default=None)


def wrong_weekday(text: str, today: date) -> tuple[str, date] | None:
    """"Wednesday, January 5" when that is a Tuesday: the words, and the date."""
    for m in _NAMED.finditer(text):
        day = _date(m, today)
        if day and day.weekday() != _WEEKDAYS[m["weekday"].casefold()]:
            return m[0], day
    return None


_NEXT = re.compile(rf"\b(?:next|nächste[nrsm]?|kommende[nrsm]?) ({_any(_WEEKDAYS)})\b|\b({_any(_WEEKDAYS)}) (?:prochain|next week|nächste woche)\b", re.I)


_NEXT_WEEK = re.compile(r"\b(?:next week|(?:nächste|kommende)[nr]? woche|semaine prochaine)\b", re.I)
_PART = re.compile(r" (?:morning|afternoon|evening|night|matin|après-midi|soir)\b", re.I)


def add_dates(text: str, days: Iterable[date], today: date, written: Callable[[date], str]) -> tuple[str, str]:
    """Puts its date behind each weekday that has none, if `days` holds just one such day. Also gives a weekday where that is unclear."""
    there = {x for m in _ON.finditer(text) if (x := _date(m, today))}
    dated = [m.span() for m in _NAMED.finditer(text)]
    unclear = ""
    for m in reversed(list(_BARE.finditer(text))):
        if any(start <= m.start() < end for start, end in dated):
            continue
        meant = {x for x in days if x.weekday() == _WEEKDAYS[m[1].casefold()]}
        if meant & there:
            continue
        if len(meant) != 1:
            unclear = m[0]
            continue
        part = _PART.match(text, m.end())
        at = part.end() if part else m.end()
        text = f"{text[:at]}, {written(min(meant))}{text[at:]}"
    return text, unclear


def in_next_week(text: str, today: date) -> set[date]:
    """"Next Thursday" is the one after this Sunday, so on a Thursday it is not today."""
    monday = today + timedelta(days=7 - today.weekday())
    days = {monday + timedelta(days=_WEEKDAYS[(m[1] or m[2]).casefold()]) for m in _NEXT.finditer(text)}
    return days or {monday + timedelta(days=n) for n in range(7) if _NEXT_WEEK.search(text)}


def named_days(text: str, today: date, ahead: int = 14) -> list[list[date]]:
    """For each day a text names, the dates it can be. "Tuesday" alone may be this week's or next week's."""
    found = [[day] for m in _ON.finditer(text) if (day := _date(m, today))]
    rest = _ON.sub(" ", _NAMED.sub(" ", text))
    for m in _BARE.finditer(rest):
        found.append([x for x in (today + timedelta(days=n) for n in range(ahead)) if x.weekday() == _WEEKDAYS[m[1].casefold()]])
    if re.search(r"\b(?:today|heute|aujourd['’]hui)\b", rest, re.I):
        found.append([today])
    if re.search(r"\b(?:tomorrow|demain)\b|(?<!guten )\bmorgen\b", rest, re.I):
        found.append([today + timedelta(days=1)])
    return found
