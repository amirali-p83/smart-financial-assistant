"""Unit tests for the deterministic Persian parsers (docs/07 §7.7).

These do not touch the database or the LLM — they verify the amount, date and
normaliser parsers against a fixed table of inputs/outputs.
"""

from datetime import date

import pytest

from app.assistant.amount_parser import AmountParseError, parse_amount_to_rial
from app.assistant.date_parser import DateParseError, parse_date_to_gregorian
from app.assistant.normalizer import normalize_persian


# --- normaliser --------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("۲۰ میلیون", "20 میلیون"),
        ("يک و كی", "یک و کی"),
        ("۰۱۲۳۴۵۶۷۸۹", "0123456789"),
        ("١٢٣", "123"),
        ("۱۲،۵۰۰", "12,500"),
        ("نیم\u200bفاصله", "نیمفاصله"),
        ("  چند   فاصله  ", "چند فاصله"),
    ],
)
def test_normalize_persian(raw: str, expected: str) -> None:
    assert normalize_persian(raw) == expected


# --- amount parser -----------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "expected_rial"),
    [
        # digits with scale + unit
        ("۲۰ میلیون تومان", 200_000_000),
        ("20,000,000 تومان", 200_000_000),
        ("12.5 میلیون", 125_000_000),
        ("350 هزار تومن", 3_500_000),
        ("۱.۵ میلیارد تومان", 15_000_000_000),
        # rial unit
        ("۱۲۰۰۰۰۰ ریال", 1_200_000),
        ("سه میلیون ریال", 3_000_000),
        # word numbers
        ("دو و نیم میلیون", 25_000_000),
        ("بیست میلیون تومن", 200_000_000),
        ("صد و پنجاه هزار تومان", 1_500_000),
        ("دویست و سی هزار تومان", 2_300_000),
        ("پنج میلیون", 50_000_000),
        # bare scale
        ("میلیون تومان", 10_000_000),
        # embedded in a sentence
        ("هزینه برق ۳۵۰ هزار تومن بود", 3_500_000),
    ],
)
def test_parse_amount_to_rial(text: str, expected_rial: int) -> None:
    assert parse_amount_to_rial(text) == expected_rial


def test_parse_amount_raises_on_missing() -> None:
    with pytest.raises(AmountParseError):
        parse_amount_to_rial("سلام حالت چطوره؟")


# --- date parser -------------------------------------------------------------
TODAY = date(2026, 11, 19)  # Jalali 1405/08/28 (Aban 28)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("۲۵ آذر ۱۴۰۵", date(2026, 12, 16)),
        ("1405/9/25", date(2026, 12, 16)),
        ("1405-9-25", date(2026, 12, 16)),
        ("امروز", date(2026, 11, 19)),
        ("دیروز", date(2026, 11, 18)),
        ("پریروز", date(2026, 11, 17)),
        ("فردا", date(2026, 11, 20)),
        ("پس فردا", date(2026, 11, 21)),
        ("۳ روز دیگه", date(2026, 11, 22)),
        ("5 روز پیش", date(2026, 11, 14)),
        ("هفته آینده", date(2026, 11, 26)),
        ("اول ماه", date(2026, 10, 23)),  # 1st of Aban 1405
        ("آخر ماه", date(2026, 11, 21)),  # 30th of Aban 1405
        ("ماه آینده", date(2026, 12, 19)),  # 28th of Azar 1405
    ],
)
def test_parse_date(text: str, expected: date) -> None:
    assert parse_date_to_gregorian(text, today=TODAY) == expected


def test_parse_date_raises_on_missing() -> None:
    with pytest.raises(DateParseError):
        parse_date_to_gregorian("سلام", today=TODAY)
