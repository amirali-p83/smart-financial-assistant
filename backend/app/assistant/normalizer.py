"""Persian text normalisation (docs/07 §7.2 step 2).

Deterministic, locale-independent. Applied to every user command before it reaches
the LLM and before the amount/date parsers run. The output keeps Persian letters
and digits; only the ambiguous/variant forms are collapsed.
"""

from __future__ import annotations

import re
import unicodedata

# Arabic → Persian letter forms
_ARABIC_TO_PERSIAN = str.maketrans({"ي": "ی", "ك": "ک", "ؤ": "و", "إ": "ا", "أ": "ا", "ة": "ه"})

# Persian/Arabic digits → ASCII
_DIGIT_TO_ASCII = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# Persian punctuation that should become the ASCII equivalent for parsing
_PUNCT_MAP = str.maketrans({"،": ",", "٫": ".", "٪": "%", "×": "*", "÷": "/"})

# Zero-width and other invisible marks that break tokenisation
_INVISIBLE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff\u2060]")


def normalize_persian(text: str) -> str:
    """Canonicalise a user command.

    1. NFC unicode normalisation (composes combining marks)
    2. Arabic letters → Persian (ي→ی, ك→ک, …)
    3. Persian/Arabic digits → ASCII digits
    4. Persian punctuation → ASCII (،→,  ٫→.  ٪→%)
    5. Strip zero-width / bidi control characters
    6. Collapse runs of whitespace
    """
    if not text:
        return ""
    step = unicodedata.normalize("NFC", text)
    step = step.translate(_ARABIC_TO_PERSIAN)
    step = step.translate(_DIGIT_TO_ASCII)
    step = step.translate(_PUNCT_MAP)
    step = _INVISIBLE.sub("", step)
    step = re.sub(r"\s+", " ", step)
    return step.strip()
