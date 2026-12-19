from fractions import Fraction
from math import floor

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.errors import RuleViolation
from app.domain.money import (
    MAX_AMOUNT_RIAL,
    format_toman,
    percent_change,
    rial_to_toman_parts,
    toman_to_rial,
    validate_amount_rial,
)


# TC-01: floats and other non-integers are rejected
@pytest.mark.parametrize("bad", [1.5, 1.0, "100", None, True, False, 10.0**3])
def test_tc01_non_integer_amounts_rejected(bad: object) -> None:
    with pytest.raises(RuleViolation) as error:
        validate_amount_rial(bad)
    assert error.value.code == "VALIDATION_ERROR"


# TC-05: amount limits (1 … 10^13 rial)
@pytest.mark.parametrize("bad", [0, -1, MAX_AMOUNT_RIAL + 1, -(10**15)])
def test_tc05_out_of_range_amounts_rejected(bad: int) -> None:
    with pytest.raises(RuleViolation) as error:
        validate_amount_rial(bad)
    assert error.value.code == "AMOUNT_OUT_OF_RANGE"


@pytest.mark.parametrize("ok", [1, 10, 200_000_000, MAX_AMOUNT_RIAL])
def test_tc05_boundaries_accepted(ok: int) -> None:
    assert validate_amount_rial(ok) == ok


# TC-03: rial/toman conversion (R-02)
def test_tc03_twenty_million_toman_is_200m_rial() -> None:
    assert toman_to_rial(20_000_000) == 200_000_000


def test_tc03_toman_conversion_rejects_non_integers() -> None:
    for bad in (1.5, "5", True):
        with pytest.raises(RuleViolation):
            toman_to_rial(bad)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("rial", "expected"),
    [
        (200_000_000, "۲۰,۰۰۰,۰۰۰"),
        (0, "۰"),
        (10, "۱"),
        (123, "۱۲٫۳"),
        (5, "۰٫۵"),
        (-30_000_000, "−۳,۰۰۰,۰۰۰"),
        (MAX_AMOUNT_RIAL, "۱,۰۰۰,۰۰۰,۰۰۰,۰۰۰"),
    ],
)
def test_tc03_format_matches_frontend(rial: int, expected: str) -> None:
    assert format_toman(rial) == expected


@given(st.integers(min_value=-(10**13), max_value=10**13))
def test_tc02_toman_parts_recombine_exactly(rial: int) -> None:
    whole, rest = rial_to_toman_parts(rial)
    assert whole * 10 + rest == rial
    assert abs(rest) < 10


@given(st.integers(min_value=0, max_value=10**12))
def test_tc02_toman_roundtrip(toman: int) -> None:
    assert rial_to_toman_parts(toman_to_rial(toman)) == (toman, 0)


# TC-21: percent change with integer half-up rounding (R-16)
def test_tc21_documented_example() -> None:
    assert percent_change(512, 500) == 2


def test_tc21_zero_previous_is_none() -> None:
    assert percent_change(100, 0) is None
    assert percent_change(0, 0) is None


@pytest.mark.parametrize(
    ("current", "previous", "expected"),
    [(105, 100, 5), (95, 100, -5), (0, 100, -100), (200, 100, 100), (1, 8, -87), (3, 2, 50)],
)
def test_tc21_known_values(current: int, previous: int, expected: int) -> None:
    assert percent_change(current, previous) == expected


def test_tc21_half_rounds_up_including_negatives() -> None:
    assert percent_change(1005, 1000) == 1  # 0.5 → 1
    assert percent_change(995, 1000) == 0  # -0.5 → 0 (half up)


@given(st.integers(0, 10**13), st.integers(1, 10**13))
def test_tc21_matches_exact_rational_reference(current: int, previous: int) -> None:
    exact = Fraction((current - previous) * 100, previous)
    assert percent_change(current, previous) == floor(exact + Fraction(1, 2))
