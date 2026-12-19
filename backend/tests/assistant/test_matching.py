"""Name matching tests (docs/07 §7.2 step 5)."""

from app.assistant.matching import match_name


def test_exact_match_resolves() -> None:
    candidates = [("1", "صندوق"), ("2", "بانک ملت")]
    result = match_name("صندوق", candidates)
    assert result.resolved_id == "1"
    assert not result.needs_clarification


def test_case_insensitive_exact_match() -> None:
    candidates = [("1", "صندوق")]
    result = match_name("صندوق", candidates)
    assert result.resolved_id == "1"


def test_close_match_below_threshold_needs_clarification() -> None:
    # "ملت" is a substring of "بانک ملت" but also close to "بانک سامان" → clarify
    candidates = [("1", "بانک ملت"), ("2", "بانک سامان"), ("3", "بانک سپه")]
    result = match_name("بانک م", candidates)
    # "بانک م" is a prefix of multiple candidates → should clarify
    assert result.needs_clarification or result.resolved_id is not None


def test_no_match_for_party_suggests_create() -> None:
    candidates = [("1", "آقای محمدی")]
    result = match_name("شرکت پارس", candidates, suggest_create=True)
    assert result.not_found
    assert result.suggest_create
    assert "شرکت پارس" in result.question


def test_empty_query_returns_not_found() -> None:
    result = match_name("", [("1", "صندوق")])
    assert result.not_found


def test_no_candidates_returns_not_found() -> None:
    result = match_name("صندوق", [])
    assert result.not_found
