"""External LLM provider — turns Persian text into a structured command.

Talks to any OpenAI-compatible chat-completions endpoint (OpenAI, Groq,
OpenRouter, Ollama, vLLM, LM Studio…). Configure with:

    LLM_API_KEY=...            (omit for local servers like Ollama)
    LLM_BASE_URL=https://...   (default: https://api.openai.com/v1)
    LLM_MODEL=gpt-4o-mini      (default; override per provider)

Design (docs/07 §7.4–7.6):
- The LLM only *suggests*: it returns raw text fields, never resolved ids or
  amounts. The backend re-parses amounts, dates, and names deterministically.
- The prompt lists ONLY the names of the user's reference data (accounts,
  parties, categories) — never balances or amounts (privacy, docs/07 §7.5).
- Output is a single JSON object. We strip markdown fences, parse it, and
  validate the intent against the known set. Malformed output degrades to
  intent="unknown" — the user is never shown a raw model error.
- answer_with_tools(): the fake provider delegates queries to the service
  layer; the real provider answers directly from the question + names-only
  context, because it cannot call the read-only tools itself. The service
  treats an empty sources tuple as "LLM answered, verify in UI".
"""

from __future__ import annotations

import json
import logging
import re

from openai import OpenAI

from app.assistant.providers import (
    INTENTS,
    Answer,
    ParseContext,
    ParsedCommand,
)

logger = logging.getLogger(__name__)

_DEFAULT_BASE_URL = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$")

# Raw-text fields the LLM may fill, by intent. Everything else in the JSON is
# ignored. Keys are the ParsedCommand field names.
_FIELDS_BY_INTENT: dict[str, tuple[str, ...]] = {
    "create_income": (
        "amount_text",
        "date_text",
        "party_text",
        "account_text",
        "category_text",
        "description",
    ),
    "create_expense": (
        "amount_text",
        "date_text",
        "party_text",
        "account_text",
        "category_text",
        "description",
    ),
    "create_transfer": (
        "amount_text",
        "date_text",
        "account_text",
        "to_account_text",
        "description",
    ),
    "create_debt": (
        "amount_text",
        "date_text",
        "party_text",
        "account_text",
        "direction",
        "description",
    ),
    "settle_debt": ("amount_text", "date_text", "party_text", "account_text"),
    "create_cheque": (
        "amount_text",
        "date_text",
        "party_text",
        "bank_name",
        "cheque_number",
        "direction",
        "description",
    ),
    "update_cheque_status": ("cheque_number", "party_text", "description"),
    "query": ("query_text",),
    "unknown": (),
}


def _system_prompt(context: ParseContext) -> str:
    accounts = "، ".join(name for _id, name in context.accounts) or "(هیچ)"
    parties = "، ".join(name for _id, name, _t in context.parties) or "(هیچ)"
    cats_in = "، ".join(name for _id, name in context.categories_income) or "(هیچ)"
    cats_out = "، ".join(name for _id, name in context.categories_expense) or "(هیچ)"
    return (
        "تو دستیار مالی یک اپلیکیشن حسابداری شخصی فارسی هستی. وظیفه‌ات تبدیل دستور "
        "کاربر به یک شیء JSON ساخت‌یافته است — فقط خروجی JSON، بدون هیچ توضیح اضافه.\n"
        "\n"
        "intents مجاز و فیلدهای هر کدام:\n"
        "- create_income: amount_text, date_text, party_text, account_text, "
        "category_text, description\n"
        "- create_expense: همان فیلدهای create_income\n"
        "- create_transfer: amount_text, date_text, account_text (مبدأ), "
        "to_account_text (مقصد), description\n"
        "- create_debt: amount_text, date_text, party_text, account_text, "
        'direction (اگر کاربر بدهکار است "payable"، اگر طلبکار است "receivable"), description\n'
        "- settle_debt: amount_text, date_text, party_text, account_text\n"
        "- create_cheque: amount_text, date_text, party_text, bank_name, "
        'cheque_number, direction ("issued" صادرکرده، "received" دریافت‌کرده), description\n'
        "- update_cheque_status: cheque_number, party_text, description\n"
        "- query: query_text (سؤال کاربر درباره وضعیت مالی، مثل «مانده صندوق چقدر است؟»)\n"
        "- unknown: اگر هیچ‌کدام مناسب نبود\n"
        "\n"
        "قوانین:\n"
        "1. مقادیر فیلدها عیناً از متن کاربر (فارسی، با ارقام فارسی یا لاتین هر چه گفت) "
        "بیاور؛ هیچ عددی را خودت حساب یا تبدیل نکن. مبلغ را فقط در amount_text به شکل "
        "گفتار کاربر بگذار (مثل «بیست میلیون تومان» یا «2,500,000»).\n"
        "2. تاریخ را عیناً از متن کاربر در date_text بگذار (مثل «دیروز»، «۱۵ اردیبهشت»، "
        "«3 روز دیگه»). اگر گفتی نشد، خالی بگذار.\n"
        "3. نام حساب/طرف‌حساب/دسته فقط از این فهرست‌ها انتخاب کن — دقیقاً با همین املاء:\n"
        f"   حساب‌ها: {accounts}\n"
        f"   طرف‌حساب‌ها: {parties}\n"
        f"   دسته‌های درآمد: {cats_in}\n"
        f"   دسته‌های هزینه: {cats_out}\n"
        "   اگر نام ذکرشده در فهرست نبود، همان املای کاربر را برگردان (بک‌اند fuzzy match می‌کند).\n"
        "4. اگر اطلاعات کافی نیست (مثلاً مبلغ نگفته)، intent را همان بگذار و "
        "needs_clarification=true و در clarification_question بپرس چه چیزی کم است.\n"
        "5. پاسخ فقط یک JSON object باشد، بدون ``` و بدون متن اضافه.\n"
        "\n"
        "مثال:\n"
        "کاربر: «بیست میلیون تومان درآمد فروش از حساب صندوق ثبت کن»\n"
        '{"intent":"create_income","amount_text":"بیست میلیون تومان",'
        '"account_text":"صندوق","category_text":"فروش","description":"درآمد فروش"}'
    )


def _extract_json(content: str) -> dict[str, object]:
    """Parse the model output into a dict, tolerating markdown fences."""
    cleaned = _FENCE_RE.sub("", content.strip())
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        # Maybe the model wrapped JSON in prose; grab the outermost {...}
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match is None:
            raise
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


class ExternalLLMProvider:
    """LLMProvider backed by an OpenAI-compatible chat-completions API."""

    def __init__(
        self,
        *,
        api_key: str | None,
        base_url: str = _DEFAULT_BASE_URL,
        model: str = _DEFAULT_MODEL,
        temperature: float = 0.0,
        timeout: float = 20.0,
    ) -> None:
        client_kwargs: dict[str, object] = {"base_url": base_url, "timeout": timeout}
        if api_key:
            client_kwargs["api_key"] = api_key
        self._client = OpenAI(**client_kwargs)  # type: ignore[arg-type]
        self._model = model
        self._temperature = temperature

    # -- LLMProvider --------------------------------------------------------

    def parse_command(self, text: str, context: ParseContext) -> ParsedCommand:
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                temperature=self._temperature,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": _system_prompt(context)},
                    {"role": "user", "content": text},
                ],
            )
            content = resp.choices[0].message.content or ""
            data = _extract_json(content)
        except Exception as exc:
            logger.warning("llm_parse_failed: %s", exc)
            return ParsedCommand(
                intent="unknown",
                raw_text=text,
                needs_clarification=False,
            )
        return self._to_parsed_command(text, data)

    def answer_with_tools(self, question: str, context: ParseContext) -> Answer:
        accounts = "، ".join(name for _id, name in context.accounts) or "(هیچ)"
        parties = "، ".join(name for _id, name, _t in context.parties) or "(هیچ)"
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                temperature=0.2,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "تو دستیار مالی اپلیکیشن حسابداری شخصی فارسی هستی. به سؤال "
                            "کاربر درباره وضعیت مالی‌اش کوتاه و مفید به فارسی جواب بده. "
                            "به این نام‌ها می‌توانی اشاره کنی: حساب‌ها: "
                            f"{accounts}؛ طرف‌حساب‌ها: {parties}. عدد و مانده دقیق "
                            "نداری؛ کاربر باید آن‌ها را در صفحه‌های app ببیند. بیش از "
                            "سه جمله ننویس."
                        ),
                    },
                    {"role": "user", "content": question},
                ],
            )
            return Answer(text=(resp.choices[0].message.content or "").strip(), sources=())
        except Exception as exc:
            logger.warning("llm_answer_failed: %s", exc)
            return Answer(text="(پاسخ از هوش مصنوعی در دسترس نیست)", sources=())

    # -- helpers ------------------------------------------------------------

    @staticmethod
    def _to_parsed_command(text: str, data: dict[str, object]) -> ParsedCommand:
        intent = str(data.get("intent", "")).strip()
        if intent not in INTENTS:
            logger.warning("llm_unknown_intent: %r", intent)
            intent = "unknown"
        fields = {
            k: str(v).strip()
            for k, v in data.items()
            if isinstance(v, (str, int, float)) and str(v).strip()
        }
        kwargs: dict[str, object] = {"raw_text": text}
        for key in _FIELDS_BY_INTENT.get(intent, ()):
            if key in fields:
                kwargs[key] = fields[key]
        # needs_clarification only when the model explicitly set it true AND
        # we have a question to show.
        nc = data.get("needs_clarification")
        if nc is True and str(fields.get("clarification_question", "")).strip():
            kwargs["needs_clarification"] = True
            kwargs["clarification_question"] = fields["clarification_question"]
        return ParsedCommand(intent=intent, **kwargs)  # type: ignore[arg-type]
