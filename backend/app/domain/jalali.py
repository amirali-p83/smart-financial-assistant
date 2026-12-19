"""Jalali (Persian) calendar helpers (docs/04-financial-rules.md R-03, R-17).

Storage is always Gregorian `date`. Conversion happens only at the input/output boundary.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import cast
from zoneinfo import ZoneInfo

import jdatetime

from app.domain.errors import RuleViolation
from app.domain.money import to_persian_digits

TEHRAN = ZoneInfo("Asia/Tehran")
MIN_YEAR = 1300
MAX_YEAR = 1600

_ARABIC_TO_ASCII = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


@dataclass(frozen=True)
class JalaliDate:
    year: int
    month: int
    day: int


def _invalid() -> RuleViolation:
    return RuleViolation("تاریخ واردشده معتبر نیست.", code="INVALID_DATE")


def jalali_to_gregorian(year: int, month: int, day: int) -> date:
    if not MIN_YEAR <= year <= MAX_YEAR:
        raise _invalid()
    try:
        return cast(date, jdatetime.date(year, month, day).togregorian())
    except (ValueError, OverflowError) as exc:
        raise _invalid() from exc


def gregorian_to_jalali(value: date) -> JalaliDate:
    converted = jdatetime.date.fromgregorian(date=value)
    return JalaliDate(converted.year, converted.month, converted.day)


def format_jalali(value: date, *, persian_digits: bool = False) -> str:
    j = gregorian_to_jalali(value)
    text = f"{j.year:04d}/{j.month:02d}/{j.day:02d}"
    return to_persian_digits(text) if persian_digits else text


def parse_jalali(text: str) -> date:
    """Parse '1405/09/25', '1405-9-25' or Persian digits into a Gregorian date."""
    parts = text.strip().translate(_ARABIC_TO_ASCII).replace("-", "/").split("/")
    if len(parts) != 3 or not all(p.isascii() and p.isdigit() for p in parts):
        raise _invalid()
    return jalali_to_gregorian(int(parts[0]), int(parts[1]), int(parts[2]))


def is_jalali_leap(year: int) -> bool:
    return bool(jdatetime.date(year, 1, 1).isleap())


def jalali_month_range(year: int, month: int) -> tuple[date, date]:
    """First and last Gregorian day (both inclusive) of a Jalali month."""
    start = jalali_to_gregorian(year, month, 1)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return start, jalali_to_gregorian(next_year, next_month, 1) - timedelta(days=1)


def previous_jalali_month(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def tehran_today(now: datetime | None = None) -> date:
    """Today's calendar date in Tehran. `now` must be timezone-aware (default: current time)."""
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("`now` must be timezone-aware")
    return moment.astimezone(TEHRAN).date()
