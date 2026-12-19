"""Unit tests for ExternalLLMProvider — mocked OpenAI client, no network.

Covers: the JSON contract (fenced/plain/prose-wrapped output), intent
whitelisting, field mapping per intent, needs_clarification handling,
error degradation to intent=unknown, and the answer_with_tools fallback.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.assistant.external_llm import ExternalLLMProvider, _extract_json
from app.assistant.providers import ParseContext

CTX = ParseContext(
    accounts=(("a1", "صندوق"), ("a2", "بانک ملت")),
    parties=(("p1", "شرکت الف", "company"),),
    categories_income=(("c1", "فروش"),),
    categories_expense=(("c3", "اجاره"), ("c4", "خوراک")),
)


def _provider() -> ExternalLLMProvider:
    """Build a provider whose OpenAI client is a MagicMock instance."""
    with patch("app.assistant.external_llm.OpenAI") as mock_openai:
        provider = ExternalLLMProvider(api_key="sk-test", base_url="http://x/v1", model="m")
        provider._client = mock_openai.return_value
    return provider


def _chat_response(content: str) -> MagicMock:
    resp = MagicMock()
    resp.choices = [MagicMock()]
    resp.choices[0].message.content = content
    return resp


# ---------------------------------------------------------------- _extract_json


def test_extract_json_plain() -> None:
    assert _extract_json('{"intent": "query"}') == {"intent": "query"}


def test_extract_json_fenced() -> None:
    fenced = '```json\n{"intent": "query"}\n```'
    assert _extract_json(fenced) == {"intent": "query"}


def test_extract_json_wrapped_in_prose() -> None:
    prose = 'بله حتماً: {"intent": "query"} امیدوارم کمک کرده باشم'
    assert _extract_json(prose) == {"intent": "query"}


def test_extract_json_non_object_raises() -> None:
    with pytest.raises(ValueError, match="not an object"):
        _extract_json("[1, 2, 3]")


# ---------------------------------------------------------------- parse_command


def test_parse_command_income_happy_path() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"create_income","amount_text":"بیست میلیون تومان",'
        '"account_text":"صندوق","category_text":"فروش"}'
    )
    parsed = provider.parse_command("بیست میلیون تومان درآمد فروش", CTX)
    assert parsed.intent == "create_income"
    assert parsed.amount_text == "بیست میلیون تومان"
    assert parsed.account_text == "صندوق"
    assert parsed.category_text == "فروش"
    # names from context appear in the system prompt, balances never do
    sys_msg = provider._client.chat.completions.create.call_args.kwargs["messages"][0]
    assert "صندوق" in sys_msg["content"]
    assert "ریال" not in sys_msg["content"]


def test_parse_command_rejects_unknown_intent() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"delete_everything"}'
    )
    parsed = provider.parse_command("همه‌چیز را پاک کن", CTX)
    assert parsed.intent == "unknown"


def test_parse_command_ignores_fields_not_in_intent() -> None:
    """to_account_text on an income command is dropped (field whitelist)."""
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"create_income","amount_text":"۱۰۰",'
        '"to_account_text":"بانک ملت","query_text":"?!"}'
    )
    parsed = provider.parse_command("صد تومان درآمد", CTX)
    assert parsed.to_account_text == ""
    assert parsed.query_text == ""


def test_parse_command_needs_clarification_with_question() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"create_expense","needs_clarification":true,'
        '"clarification_question":"مبلغ چقدر است؟"}'
    )
    parsed = provider.parse_command("هزینه اجاره", CTX)
    assert parsed.needs_clarification is True
    assert parsed.clarification_question == "مبلغ چقدر است؟"


def test_parse_command_needs_clarification_without_question_ignored() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"create_expense","needs_clarification":true}'
    )
    parsed = provider.parse_command("هزینه اجاره", CTX)
    assert parsed.needs_clarification is False


def test_parse_command_api_error_degrades_to_unknown() -> None:
    provider = _provider()
    provider._client.chat.completions.create.side_effect = RuntimeError("boom")
    parsed = provider.parse_command("هر چی", CTX)
    assert parsed.intent == "unknown"
    assert parsed.raw_text == "هر چی"


def test_parse_command_malformed_json_degrades_to_unknown() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response("این JSON نیست")
    parsed = provider.parse_command("هر چی", CTX)
    assert parsed.intent == "unknown"


def test_parse_command_non_string_values_coerced() -> None:
    """Numeric values from the model are stringified, not dropped."""
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        '{"intent":"create_income","amount_text":2500000}'
    )
    parsed = provider.parse_command("دو و نیم میلیون", CTX)
    assert parsed.amount_text == "2500000"


# ---------------------------------------------------------------- answer_with_tools


def test_answer_with_tools_success() -> None:
    provider = _provider()
    provider._client.chat.completions.create.return_value = _chat_response(
        "مانده صندوق را در صفحه داشبورد ببینید."
    )
    answer = provider.answer_with_tools("مانده چقدر است؟", CTX)
    assert "صندوق" in answer.text or "داشبورد" in answer.text
    assert answer.sources == ()


def test_answer_with_tools_error_falls_back() -> None:
    provider = _provider()
    provider._client.chat.completions.create.side_effect = RuntimeError("down")
    answer = provider.answer_with_tools("مانده چقدر است؟", CTX)
    assert "در دسترس نیست" in answer.text
