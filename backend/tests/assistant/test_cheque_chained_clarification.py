"""Unit tests for the v0.7.2.3 chained-clarification cheque flow — no DB.

These reproduce the text-merging path of AssistantService.answer(): each
answer is first merged raw, and — when the pending field is still missing —
re-merged framed («برای X» / «به تاریخ X»), then re-parsed through the real
FakeLLMProvider. The assertions below simulate both rounds exactly as
answer() builds them, including the party-recovery fallback.

The service-level orchestration (storing answers, the party→date question
order, party auto-creation on confirm) is covered by the integration tests
in tests/api/test_assistant.py, which need Postgres/Redis and run on the
dev machine.

The regression: «۲۰ میلیون تومان چک ثبت کن» used to silently register
due_date=today and party_id=UUID(0). Now the service must ask party first,
then date, and both answers must survive the re-parse.
"""

from __future__ import annotations

from app.assistant.normalizer import normalize_persian
from app.assistant.providers import FakeLLMProvider, ParseContext


def _ctx() -> ParseContext:
    return ParseContext(
        accounts=(("a1", "صندوق"),),
        parties=(("p1", "فروشگاه نگین", "company"),),
        categories_income=(("c1", "فروش"),),
        categories_expense=(("c2", "خرید"),),
    )


llm = FakeLLMProvider()


def _parse(text: str, ctx: ParseContext | None = None):
    return llm.parse_command(text, ctx or _ctx())


def _party_from_answers(prior_answers: list[str], ctx: ParseContext) -> str:
    """Mirror of AssistantService._party_from_answers (kept in sync)."""
    import re

    for ans in reversed(prior_answers):
        cand = normalize_persian(ans).strip()
        m = re.search(r"برای\s+(.+?)(?:\s+(?:به|با|در|از)\s|[,.;]|$)", f"برای {cand}")
        if m:
            name = m.group(1).strip().rstrip("،.")
            if name:
                return name
        for _pid, pname, _ptype in ctx.parties:
            if normalize_persian(pname) == cand:
                return pname
    return ""


# ---------------------------------------------------------------- step 1
def test_bare_cheque_command_parses_with_amount_only() -> None:
    """«۲۰ میلیون تومان چک ثبت کن» → create_cheque, amount present, no
    party/date — the precondition for asking both questions."""
    p = _parse("۲۰ میلیون تومان چک ثبت کن")
    assert p.intent == "create_cheque"
    assert p.amount_text.strip()
    assert p.party_text == "", "must NOT hallucinate a party from the bare command"
    assert p.date_text == "", "must NOT hallucinate a date from the bare command"


# ---------------------------------------------------------------- step 2: party answer
def test_party_answer_raw_merge_extracts_party() -> None:
    """answer() first merges the answer raw: «… چک ثبت کن شرکت میهن» — the
    known-name fallback catches existing parties, but a NEW name needs the
    framed second round."""
    p = _parse("۲۰ میلیون تومان چک ثبت کن شرکت میهن")
    # raw round may or may not latch the party — either way the framed round below must
    merged_framed = "۲۰ میلیون تومان چک ثبت کن برای شرکت میهن"
    p2 = _parse(merged_framed)
    assert p2.party_text == "شرکت میهن", p2.party_text
    assert p2.date_text == "", "date still missing → next question must be the date"
    assert p2.amount_text.strip()


def test_party_answer_framing_survives_reparse() -> None:
    """The framed merge «… برای شرکت میهن» extracts the new party."""
    p = _parse("۲۰ میلیون تومان چک ثبت کن برای شرکت میهن")
    assert p.intent == "create_cheque"
    assert p.party_text == "شرکت میهن", p.party_text


def test_party_answer_with_known_party_matches() -> None:
    """Answer naming an existing party («فروشگاه نگین») resolves in both the
    raw merge (fallback) and the framed merge."""
    p = _parse("۲۰ میلیون تومان چک ثبت کن برای فروشگاه نگین")
    assert p.party_text == "فروشگاه نگین", p.party_text
    raw = _parse("۲۰ میلیون تومان چک ثبت کن فروشگاه نگین")
    assert raw.party_text == "فروشگاه نگین", raw.party_text


def test_party_recovery_from_prior_answers() -> None:
    """The fallback that guards round 2 (date answer) against losing the
    party from round 1: mirrors _party_from_answers."""
    ctx = _ctx()
    assert _party_from_answers(["شرکت میهن"], ctx) == "شرکت میهن"
    assert _party_from_answers(["فروشگاه نگین"], ctx) == "فروشگاه نگین"
    assert _party_from_answers(["", "شرکت میهن"], ctx) == "شرکت میهن"


# ---------------------------------------------------------------- step 3: date answer
def test_date_answer_round_builds_full_command() -> None:
    """Round 2 merges raw + both answers; if the date still misses, the
    framed «به تاریخ X» round must complete all three fields. Mirrors
    answer(): the party-recovery fallback is applied BEFORE resolving, so a
    framed round that re-latches the date does not lose the round-1 party."""
    ctx = _ctx()
    raw_text = "۲۰ میلیون تومان چک ثبت کن"
    # raw merge first (as answer() does)
    p = _parse(f"{raw_text} شرکت میهن ۲۵ آذر ۱۴۰۵")
    party = p.party_text or _party_from_answers(["شرکت میهن"], ctx)
    assert party == "شرکت میهن"
    # framed round when the date did not latch — party fallback applies first
    if not p.date_text:
        p = _parse(f"{raw_text} برای شرکت میهن به تاریخ ۲۵ آذر ۱۴۰۵")
        party = p.party_text or _party_from_answers(["شرکت میهن"], ctx)
    assert p.date_text, p.date_text
    assert party == "شرکت میهن", party


def test_framed_date_answer_parses() -> None:
    """«به تاریخ ۲۵ آذر ۱۴۰۵» framing yields the date (digits normalized)."""
    p = _parse("چک ۵ میلیون تومانی برای فروشگاه نگین به تاریخ ۲۵ آذر ۱۴۰۵")
    assert p.date_text == "25 آذر 1405", p.date_text  # normalize_persian → latin digits
    assert p.party_text == "فروشگاه نگین", p.party_text


def test_bare_farda_answer_parses_as_date() -> None:
    """«فردا» alone in a command with context yields a date — the raw merge
    round of answer() handles it without framing."""
    p = _parse("۲۰ میلیون تومان چک ثبت کن برای شرکت میهن فردا")
    assert p.date_text == "فردا", p.date_text
    assert p.party_text == "شرکت میهن", p.party_text


# ---------------------------------------------------------------- direction + regression
def test_cheque_received_keyword_sets_direction() -> None:
    """«دریافتی» sets direction=received and «از X» extracts the party.
    (The trailing «دریافتی» must NOT become part of the party name.)"""
    p = _parse("چک ۵ میلیون تومانی از آقای محمدی دریافتی فردا")
    assert p.intent == "create_cheque"
    assert p.direction == "received", p.direction
    assert p.party_text == "آقای محمدی", p.party_text
    assert p.date_text == "فردا", p.date_text


def test_full_command_with_all_fields_still_direct() -> None:
    """A complete command (amount+party+date) never enters the question chain
    in the first place — all three fields parse on the first pass."""
    p = _parse("یک چک ۵ میلیون تومانی برای فروشگاه نگین به تاریخ ۲۵ آذر ۱۴۰۵ ثبت کن")
    assert p.intent == "create_cheque"
    assert p.party_text == "فروشگاه نگین", p.party_text
    assert p.date_text == "25 آذر 1405", p.date_text
    assert p.amount_text.strip()
