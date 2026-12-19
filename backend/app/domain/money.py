"""Money helpers. Amounts are integer RIALS (docs/04-financial-rules.md R-01, R-02).

Floating point is never used for money anywhere in the backend.
"""

from app.domain.errors import RuleViolation

RIAL_PER_TOMAN = 10
MIN_AMOUNT_RIAL = 1
MAX_AMOUNT_RIAL = 10**13  # mirrors the database CHECK constraints

_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


def validate_amount_rial(value: object, *, field: str = "amount_rial") -> int:
    """Return `value` if it is an integer rial amount within limits, else raise.

    Rejects floats, strings, decimals and bools (bool is an int subclass in Python).
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise RuleViolation(
            "مبلغ باید یک عدد صحیح (ریال) باشد.",
            code="VALIDATION_ERROR",
            details=[{"field": field, "issue": "not_integer"}],
        )
    if not MIN_AMOUNT_RIAL <= value <= MAX_AMOUNT_RIAL:
        raise RuleViolation(
            "مبلغ خارج از محدوده مجاز است.",
            code="AMOUNT_OUT_OF_RANGE",
            details=[
                {
                    "field": field,
                    "issue": "out_of_range",
                    "min_rial": MIN_AMOUNT_RIAL,
                    "max_rial": MAX_AMOUNT_RIAL,
                }
            ],
        )
    return value


def toman_to_rial(toman: int) -> int:
    if isinstance(toman, bool) or not isinstance(toman, int):
        raise RuleViolation("مبلغ باید یک عدد صحیح باشد.", code="VALIDATION_ERROR")
    return toman * RIAL_PER_TOMAN


def rial_to_toman_parts(rial: int) -> tuple[int, int]:
    """Split rials into (whole tomans, leftover rials 0..9); the sign applies to both."""
    whole, rest = divmod(abs(rial), RIAL_PER_TOMAN)
    return (-whole, -rest) if rial < 0 else (whole, rest)


def to_persian_digits(text: str) -> str:
    return "".join(_PERSIAN_DIGITS[int(ch)] if ch.isascii() and ch.isdigit() else ch for ch in text)


def format_toman(rial: int) -> str:
    """Display format identical to the frontend: 200_000_000 → '۲۰,۰۰۰,۰۰۰'.

    A non-whole toman amount shows one decimal digit ('۱۲٫۳'). Negative values use U+2212.
    """
    whole, rest = divmod(abs(rial), RIAL_PER_TOMAN)
    text = f"{whole:,}" + (f"٫{rest}" if rest else "")
    return to_persian_digits(f"−{text}" if rial < 0 else text)


def percent_change(current: int, previous: int) -> int | None:
    """Change from `previous` to `current` in whole percent, using integer math (R-16).

    Rounding is "half up" (floor(x + 1/2)). Returns None when `previous` is 0.
    Example: previous 500, current 512 → 2.4 → 2.
    """
    if previous == 0:
        return None
    numerator = (current - previous) * 100
    return (2 * numerator + previous) // (2 * previous)
