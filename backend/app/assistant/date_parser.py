"""Deterministic Persian date parser (docs/07 §7.2 step 5).

Turns natural-language date phrases into Gregorian `date` objects (the backend
storage format). The "today" reference comes from the server clock (Asia/Tehran)
and is injected so tests are deterministic.

Handles:
  - Absolute Jalali: "۲۵ آذر ۱۴۰۵", "1405/9/25", "1405-9-25"
  - Relative: "امروز", "دیروز", "پریروز", "فردا", "پس‌فردا"
  - End/start of month: "آخر این ماه", "آخر ماه", "اول ماه", "اول این ماه"
  - Offset: "۳ روز دیگه", "۵ روز پیش", "هفته آینده", "هفته پیش"
  - Next/last month named: "ماه آینده", "ماه گذشته"

Returns `date`. Raises `DateParseError` when no date expression is found or the
date is invalid.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

import jdatetime

from app.assistant.normalizer import normalize_persian
from app.domain.errors import RuleViolation

_MONTHS = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5,
    "شهریور": 6, "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10, "بهمن": 11, "اسفند": 12,
}

_ABSOLUTE_RE = re.compile(
    r"(?:(\d{1,4})\s*[/\-]\s*(\d{1,2})\s*[/\-]\s*(\d{1,2}))"  # y/m/d
    r"|(\d{1,2})\s+(" + "|".join(_MONTHS) + r")\s+(\d{2,4})",  # day month year
)

_DAY_OFFSET_RE = re.compile(r"(\d+)\s*روز\s*(دیگه|بعد|پیش|قبل)")
_WEEK_OFFSET_RE = re.compile(r"(\d+)\s*هفته\s*(دیگه|بعد|پیش|قبل)")


class DateParseError(RuleViolation):
    def __init__(self, message: str = "تاریخ را متوجه نشدم.") -> None:
        super().__init__(message, code="DATE_UNPARSEABLE")


def _today_jalali(today: date) -> jdatetime.date:
    return jdatetime.date.fromgregorian(date=today)


def _last_day_of_month(jy: int, jm: int) -> int:
    if jm <= 6:
        return 31
    if jm <= 11:
        return 30
    # Esfand: 30 in leap years, 29 otherwise
    return 30 if jdatetime.date(jy, 1, 1).isleap() else 29


def parse_date_to_gregorian(text: str, *, today: date) -> date:
    """Parse the first date expression in `text` into a Gregorian date.

    `today` is the server reference (Asia/Tehran), injected for testability.
    """
    normalized = normalize_persian(text)

    # --- relative keywords (longer matches first so "پس فردا" wins over "فردا") ---
    today_j = _today_jalali(today)
    relatives = {
        "پس فردا": today + timedelta(days=2),
        "پسفردا": today + timedelta(days=2),
        "پریروز": today - timedelta(days=2),
        "دیروز": today - timedelta(days=1),
        "امروز": today,
        "فردا": today + timedelta(days=1),
    }
    for kw, value in relatives.items():
        if kw in normalized:
            return value

    # --- N روز دیگه/پیش ---
    m = _DAY_OFFSET_RE.search(normalized)
    if m:
        n = int(m.group(1))
        direction = m.group(2)
        sign = 1 if direction in ("دیگه", "بعد") else -1
        return today + timedelta(days=sign * n)

    # --- N هفته دیگه/پیش ---
    m = _WEEK_OFFSET_RE.search(normalized)
    if m:
        n = int(m.group(1))
        direction = m.group(2)
        sign = 1 if direction in ("دیگه", "بعد") else -1
        return today + timedelta(weeks=sign * n)

    # bare "هفته آینده" / "هفته پیش"
    if "هفته آینده" in normalized or "هفته بعد" in normalized:
        return today + timedelta(weeks=1)
    if "هفته پیش" in normalized or "هفته قبل" in normalized:
        return today - timedelta(weeks=1)

    # --- end / start of current Jalali month ---
    if ("آخر" in normalized and "ماه" in normalized):
        return jdatetime.date(
            today_j.year, today_j.month, _last_day_of_month(today_j.year, today_j.month)
        ).togregorian()
    if ("اول" in normalized and "ماه" in normalized) or "ابتدای ماه" in normalized:
        return jdatetime.date(today_j.year, today_j.month, 1).togregorian()

    # --- next / last month ---
    if "ماه آینده" in normalized or "ماه بعد" in normalized:
        ny, nm = today_j.year, today_j.month + 1
        if nm > 12:
            ny, nm = ny + 1, 1
        # clamp day to last of target month
        d = min(today_j.day, _last_day_of_month(ny, nm))
        return jdatetime.date(ny, nm, d).togregorian()
    if "ماه گذشته" in normalized or "ماه قبل" in normalized:
        py, pm = today_j.year, today_j.month - 1
        if pm < 1:
            py, pm = py - 1, 12
        d = min(today_j.day, _last_day_of_month(py, pm))
        return jdatetime.date(py, pm, d).togregorian()

    # --- absolute Jalali ---
    m = _ABSOLUTE_RE.search(normalized)
    if m:
        if m.group(1):  # y/m/d form
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            # 2-digit year → assume 1400s
            if y < 100:
                y += 1400
        else:  # day month-name year
            d, mo, y = int(m.group(4)), _MONTHS[m.group(5)], int(m.group(6))
            if y < 100:
                y += 1400
        try:
            return jdatetime.date(y, mo, d).togregorian()
        except ValueError as exc:
            raise DateParseError("تاریخ واردشده معتبر نیست.") from exc

    raise DateParseError("تاریخ را متوجه نشدم.")
