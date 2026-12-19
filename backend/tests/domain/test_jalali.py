from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.errors import RuleViolation
from app.domain.jalali import (
    MAX_YEAR,
    MIN_YEAR,
    format_jalali,
    gregorian_to_jalali,
    is_jalali_leap,
    jalali_month_range,
    jalali_to_gregorian,
    parse_jalali,
    previous_jalali_month,
    tehran_today,
)


# TC-04 / R-03: anchor values (also verified against jdatetime during phase 0)
def test_tc04_known_anchors() -> None:
    assert jalali_to_gregorian(1405, 9, 25) == date(2026, 12, 16)
    assert jalali_to_gregorian(1403, 12, 30) == date(2025, 3, 20)
    assert jalali_to_gregorian(1405, 1, 1) == date(2026, 3, 21)
    assert gregorian_to_jalali(date(2026, 10, 25)).month == 8
    assert format_jalali(date(2026, 12, 16)) == "1405/09/25"
    assert format_jalali(date(2026, 12, 16), persian_digits=True) == "۱۴۰۵/۰۹/۲۵"


def test_tc04_leap_years() -> None:
    assert is_jalali_leap(1403) is True
    assert is_jalali_leap(1404) is False
    assert is_jalali_leap(1405) is False


def test_tc04_leap_day_validity() -> None:
    assert jalali_to_gregorian(1403, 12, 30) == date(2025, 3, 20)
    with pytest.raises(RuleViolation) as error:
        jalali_to_gregorian(1404, 12, 30)
    assert error.value.code == "INVALID_DATE"


@pytest.mark.parametrize(
    ("y", "m", "d"),
    [
        (1405, 0, 1),
        (1405, 13, 1),
        (1405, 1, 0),
        (1405, 7, 31),
        (1405, 1, 32),
        (1299, 1, 1),
        (1601, 1, 1),
    ],
)
def test_tc04_invalid_dates_rejected(y: int, m: int, d: int) -> None:
    with pytest.raises(RuleViolation) as error:
        jalali_to_gregorian(y, m, d)
    assert error.value.code == "INVALID_DATE"


# TC-04: every day from 1300 to 1500 round-trips and the sequence is gap-free
def test_tc04_full_range_roundtrip_and_continuity() -> None:
    current = jalali_to_gregorian(MIN_YEAR, 1, 1)
    last = jalali_to_gregorian(1500, 12, 29)
    previous = None
    while current <= last:
        j = gregorian_to_jalali(current)
        assert jalali_to_gregorian(j.year, j.month, j.day) == current
        if previous is not None:
            assert (j.year, j.month, j.day) > previous  # strictly increasing, no repeats
        previous = (j.year, j.month, j.day)
        current += timedelta(days=1)


@given(st.integers(MIN_YEAR, MAX_YEAR - 1), st.integers(1, 12), st.integers(1, 31))
def test_tc04_property_roundtrip_or_invalid(y: int, m: int, d: int) -> None:
    try:
        g = jalali_to_gregorian(y, m, d)
    except RuleViolation:
        return  # an impossible date (e.g. 31 Mehr) must be rejected, never silently shifted
    back = gregorian_to_jalali(g)
    assert (back.year, back.month, back.day) == (y, m, d)


# R-17: month boundaries
def test_azar_1405_range() -> None:
    assert jalali_month_range(1405, 9) == (date(2026, 11, 22), date(2026, 12, 21))


def test_esfand_length_depends_on_leap_year() -> None:
    start, end = jalali_month_range(1403, 12)
    assert (end - start).days + 1 == 30
    start, end = jalali_month_range(1404, 12)
    assert (end - start).days + 1 == 29


@given(st.integers(1300, 1500), st.integers(1, 12))
def test_months_are_contiguous(year: int, month: int) -> None:
    start, end = jalali_month_range(year, month)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    assert jalali_month_range(next_year, next_month)[0] == end + timedelta(days=1)
    assert 29 <= (end - start).days + 1 <= 31


def test_previous_month_wraps_year() -> None:
    assert previous_jalali_month(1405, 1) == (1404, 12)
    assert previous_jalali_month(1405, 9) == (1405, 8)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1405/09/25", date(2026, 12, 16)),
        ("1405/9/25", date(2026, 12, 16)),
        ("۱۴۰۵/۰۹/۲۵", date(2026, 12, 16)),
        ("1405-09-25", date(2026, 12, 16)),
        (" ١٤٠٥/٠٩/٢٥ ", date(2026, 12, 16)),
    ],
)
def test_parse_jalali_accepts_common_forms(text: str, expected: date) -> None:
    assert parse_jalali(text) == expected


@pytest.mark.parametrize("text", ["", "1405/09", "abc", "1405/13/01", "1405/09/25/1", "1404/12/30"])
def test_parse_jalali_rejects_garbage(text: str) -> None:
    with pytest.raises(RuleViolation):
        parse_jalali(text)


# "today" uses the Tehran calendar, not UTC
def test_tehran_today_uses_tehran_calendar() -> None:
    assert tehran_today(datetime(2026, 12, 15, 21, 0, tzinfo=UTC)) == date(2026, 12, 16)
    assert tehran_today(datetime(2026, 12, 15, 12, 0, tzinfo=UTC)) == date(2026, 12, 15)


def test_tehran_today_requires_aware_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        tehran_today(datetime(2026, 12, 15, 12, 0))  # noqa: DTZ001 - intentionally naive
