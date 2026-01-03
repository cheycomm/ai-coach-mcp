from __future__ import annotations

import datetime as dt
from typing import Iterable, Iterator

DATE_FMT = "%m/%d/%Y"
TIME_FMT = "%H:%M"


def parse_mmddyyyy(date_str: str) -> dt.date:
    return dt.datetime.strptime(date_str, DATE_FMT).date()


def format_mmddyyyy(d: dt.date) -> str:
    return d.strftime(DATE_FMT)


def to_iso_date(d: dt.date) -> str:
    return d.isoformat()


def from_iso_date(date_str: str) -> dt.date:
    return dt.date.fromisoformat(date_str)


def is_monday(d: dt.date) -> bool:
    return d.weekday() == 0  # Monday == 0


def week_dates(start_monday: dt.date) -> Iterator[dt.date]:
    for offset in range(7):
        yield start_monday + dt.timedelta(days=offset)


def daterange(start: dt.date, end: dt.date) -> Iterable[dt.date]:
    delta = (end - start).days
    for offset in range(delta + 1):
        yield start + dt.timedelta(days=offset)

