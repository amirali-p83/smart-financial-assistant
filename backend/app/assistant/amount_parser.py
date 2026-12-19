"""Deterministic Persian amount parser (docs/07 §7.2 step 5).

Turns natural-language money phrases into integer **rials**. The LLM extracts
the raw `amount_text`; this parser decides the number, so the model can never
invent a figure the backend does not derive itself.

Handles:
  - Digits: "20000000", "20,000,000", "12.5"
  - Word numbers: "دو و نیم میلیون", "بیست میلیون", "صد و پنجاه هزار"
  - Units: تومان / تومن → ×10 ; ریال → ×1 (no suffix defaults to toman)
  - Scales: هزار (×1_000), میلیون (×1_000_000), میلیارد (×1_000_000_000)
  - "و نیم" / "و ربع" → fractional add (+0.5 / +0.25) before the scale applies

Returns rials (int). Raises `AmountParseError` when no money expression is
found or the value is ambiguous / out of range.
"""

from __future__ import annotations

import re

from app.assistant.normalizer import normalize_persian
from app.domain.errors import RuleViolation

RIAL_PER_TOMAN = 10

# --- Persian number words -----------------------------------------------------
_ONES = {
    "صفر": 0, "یک": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5,
    "شش": 6, "هفت": 7, "هشت": 8, "نه": 9,
}
_TEENS = {
    "ده": 10, "یازده": 11, "دوازده": 12, "سیزده": 13, "چهارده": 14,
    "پانزده": 15, "شانزده": 16, "هفده": 17, "هجده": 18, "نوزده": 19,
}
_TENS = {
    "بیست": 20, "سی": 30, "چهل": 40, "پنجاه": 50, "شصت": 60,
    "هفتاد": 70, "هشتاد": 80, "نود": 90,
}
_HUNDREDS = {
    "صد": 100, "دویست": 200, "سیصد": 300, "چهارصد": 400, "پانصد": 500,
    "ششصد": 600, "هفتصد": 700, "هشتصد": 800, "نهصد": 900,
}
_SCALES = {"هزار": 1_000, "میلیون": 1_000_000, "میلیارد": 1_000_000_000}
_FRACTIONS = {"نیم": 0.5, "ربع": 0.25}
_UNITS = {"تومان": "toman", "تومن": "toman", "ریال": "rial"}

_NUMBER_WORDS = set(_ONES) | set(_TEENS) | set(_TENS) | set(_HUNDREDS) | set(_FRACTIONS)

# A digit token: digits with optional thousand separators (, or space) and optional decimal (.)
_DIGIT_TOKEN = re.compile(r"^\d{1,3}(?:[, ]\d{3})*(?:\.\d+)?$|^\d+(?:\.\d+)?$")


class AmountParseError(RuleViolation):
    """Raised when the amount text cannot be resolved to a single rial value."""

    def __init__(self, message: str = "مبلغ را متوجه نشدم.") -> None:
        super().__init__(message, code="AMOUNT_UNPARSEABLE")


def _words_to_value(tokens: list[str]) -> float:
    """Parse a sequence of Persian number words into a numeric value.

    Additive grammar: [hundreds] [و] [tens|teens|ones] [و نیم|ربع]? [scale] ...
    A scale word multiplies the accumulated pre-scale value and resets it.
    """
    total = 0.0      # accumulated scaled groups
    current = 0.0    # current pre-scale accumulator
    saw_any = False
    for w in tokens:
        if w in _SCALES:
            if current == 0 and not saw_any:
                current = 1.0  # bare "میلیون" → 1 million
            total += current * _SCALES[w]
            current = 0.0
            saw_any = True
        elif w == "و":
            continue  # connector — skipped; additive combination is implicit
        elif w in _FRACTIONS:
            current += _FRACTIONS[w]
            saw_any = True
        elif w in _ONES:
            current += _ONES[w]
            saw_any = True
        elif w in _TEENS:
            current += _TEENS[w]
            saw_any = True
        elif w in _TENS:
            current += _TENS[w]
            saw_any = True
        elif w in _HUNDREDS:
            current += _HUNDREDS[w]
            saw_any = True
        else:
            raise AmountParseError("مبلغ را متوجه نشدم.")
    return total + current


def _parse_digit_token(token: str) -> float:
    cleaned = re.sub(r"[, ]", "", token)
    try:
        return float(cleaned)
    except ValueError as exc:
        raise AmountParseError("مبلغ را متوجه نشدم.") from exc


def _find_money_expression(text: str) -> tuple[list[str], str | None, str | None]:
    """Return (number_tokens, scale_word, unit_word) for the first money expression."""
    words = text.split()
    if not words:
        raise AmountParseError("مبلغ را متوجه نشدم.")

    for start in range(len(words)):
        candidate = words[start].replace("،", "")
        # --- digit path ---
        if _DIGIT_TOKEN.match(candidate):
            tokens = [words[start]]
            j = start + 1
            # collect "و <fraction|number-word>" continuations
            while j < len(words) and words[j] == "و" and j + 1 < len(words) and (
                words[j + 1] in _FRACTIONS or words[j + 1] in _NUMBER_WORDS
            ):
                tokens.append(words[j])  # و
                tokens.append(words[j + 1])
                j += 2
            scale = words[j] if j < len(words) and words[j] in _SCALES else None
            if scale:
                j += 1
            unit = _UNITS[words[j]] if j < len(words) and words[j] in _UNITS else None
            return tokens, scale, unit

        # --- word path ---
        if words[start] in _NUMBER_WORDS or words[start] in _SCALES:
            j = start
            tokens = []
            while j < len(words) and (
                words[j] in _NUMBER_WORDS or words[j] == "و"
            ):
                tokens.append(words[j])
                j += 1
            scale = words[j] if j < len(words) and words[j] in _SCALES else None
            if scale:
                j += 1
            unit = _UNITS[words[j]] if j < len(words) and words[j] in _UNITS else None
            return tokens, scale, unit

    raise AmountParseError("مبلغ را متوجه نشدم.")


def parse_amount_to_rial(text: str) -> int:
    """Parse the first money expression in `text` into integer rials."""
    normalized = normalize_persian(text)
    tokens, scale, unit = _find_money_expression(normalized)

    # value before scale/unit
    if not tokens:
        # bare scale word ("میلیون تومان") → 1 × scale
        value = 1.0
    elif _DIGIT_TOKEN.match(tokens[0].replace("،", "")):
        value = _parse_digit_token(tokens[0])
        for tok in tokens[2:]:  # tokens[1] is "و" if present
            if tok in _FRACTIONS:
                value += _FRACTIONS[tok]
            elif tok in _NUMBER_WORDS:
                # rare: "20 و 5" → treat as 25
                value += _word_token_value(tok)
    else:
        value = _words_to_value(tokens)

    if scale:
        value *= _SCALES[scale]

    if unit == "rial":
        rials = value
    else:
        rials = value * RIAL_PER_TOMAN

    rials_int = int(round(rials))
    if rials_int < 1:
        raise AmountParseError("مبلغ باید مثبت باشد.")
    return rials_int


def _word_token_value(token: str) -> float:
    """Single number word → its numeric value (used for digit continuations)."""
    return (
        _ONES.get(token, 0)
        or _TEENS.get(token, 0)
        or _TENS.get(token, 0)
        or _HUNDREDS.get(token, 0)
        or _FRACTIONS.get(token, 0)
    )
