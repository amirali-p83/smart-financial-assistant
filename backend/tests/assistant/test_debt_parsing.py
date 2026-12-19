"""v0.7.2.5 regression tests: debt/receivable parsing (FakeLLMProvider).

The user reported debts/receivables could not be registered from the smart
assistant. These tests pin the word orders that must classify as create_debt
with the right direction and a clean party name (no amount/noun leakage).
"""

from __future__ import annotations

from app.assistant.providers import FakeLLMProvider
from app.assistant.providers import ParseContext


def _ctx() -> ParseContext:
    return ParseContext(
        parties=[("p1", "شرکت میهن", "company"), ("p2", "علی رضایی", "person")],
        accounts=[("a1", "صندوق"), ("a2", "بانک ملت")],
        categories_income=[],
        categories_expense=[],
    )


def test_payable_after_preposition() -> None:
    r = FakeLLMProvider().parse_command("۲۰ میلیون تومان به علی بدهکارم", _ctx())
    assert r.intent == "create_debt"
    assert r.direction == "payable"
    assert r.party_text == "علی"


def test_owes_me_is_receivable() -> None:
    r = FakeLLMProvider().parse_command("علی ۲۰ میلیون تومان به من بدهکار است", _ctx())
    assert r.intent == "create_debt"
    assert r.direction == "receivable"
    assert r.party_text == "علی"


def test_receivable_claim_word_order() -> None:
    r = FakeLLMProvider().parse_command("۵ میلیون تومان از حسین طلب دارم", _ctx())
    assert r.intent == "create_debt"
    assert r.direction == "receivable"
    assert r.party_text == "حسین"


def test_demand_keyword_is_debt() -> None:
    """«مطالبه … از X» used to fall through to unknown (no keyword matched)."""
    r = FakeLLMProvider().parse_command("مطالبه ۳ میلیون از رضایی", _ctx())
    assert r.intent == "create_debt"
    assert r.party_text == "رضایی"


def test_for_pattern_strips_trailing_debt_noun() -> None:
    """«برای شرکت میهن ۵ میلیون بدهی» — the noun must not stick to the name."""
    r = FakeLLMProvider().parse_command("برای شرکت میهن ۵ میلیون بدهی ثبت کن", _ctx())
    assert r.intent == "create_debt"
    assert r.party_text == "شرکت میهن"


def test_loan_taken_from_bank_is_payable() -> None:
    r = FakeLLMProvider().parse_command("۲ میلیون وام گرفتم از بانک", _ctx())
    assert r.intent == "create_debt"
    assert r.direction == "payable"
    assert r.party_text == "بانک"


def test_credit_sale_direction_asked_not_guessed() -> None:
    """«به نسیه فروختم» gives no direction signal → the service must ask."""
    r = FakeLLMProvider().parse_command("۳ میلیون تومان به نسیه فروختم به مرتضی", _ctx())
    assert r.intent == "create_debt"
    assert r.direction == ""


def test_amount_does_not_leak_into_party() -> None:
    r = FakeLLMProvider().parse_command("۵۰۰ هزار تومان به علی بدهکارم", _ctx())
    assert r.party_text == "علی"
    assert "۵۰۰" not in r.party_text and "هزار" not in r.party_text
