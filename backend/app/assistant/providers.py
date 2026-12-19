"""Assistant provider layer (docs/07 §7.6).

The LLM is a *suggester*, never a decider: it turns text into a structured
`ParsedCommand` of raw fields. The `AssistantService` then resolves those raw
fields with the deterministic parsers (amount/date/matching) and validates the
result with the same Pydantic schemas the public API uses.

`FakeLLMProvider` is a deterministic, rule-based intent classifier used in CI
and tests. `ExternalLLMProvider` calls a real LLM over HTTP with a JSON-Schema
constrained response (network/key required; not exercised in the sandbox).
`FakeSpeechProvider` returns a fixed transcript for tests; real Whisper lives
behind `SpeechProvider` and is measured separately (docs/07 §7.6.1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from app.assistant.normalizer import normalize_persian

# --- intents ---
Intent = str  # one of the literals below
INTENTS = frozenset(
    {
        "create_income",
        "create_expense",
        "create_transfer",
        "create_debt",
        "settle_debt",
        "create_cheque",
        "update_cheque_status",
        "query",
        "unknown",
    }
)


@dataclass(frozen=True)
class ParseContext:
    """Read-only context handed to the LLM: only the *names* of the user's
    reference data. Balances and amounts are never sent (docs/07 §7.5)."""

    accounts: tuple[tuple[str, str], ...]  # (id, name)
    parties: tuple[tuple[str, str, str], ...]  # (id, name, type)
    categories_income: tuple[tuple[str, str], ...]
    categories_expense: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ParsedCommand:
    """Structured suggestion from the LLM. Fields are raw text as they appeared
    in the user's command; the backend resolves them deterministically."""

    intent: Intent
    raw_text: str
    amount_text: str = ""
    date_text: str = ""
    party_text: str = ""
    account_text: str = ""
    to_account_text: str = ""
    category_text: str = ""
    direction: str = ""  # debt/cheque direction keyword
    cheque_number: str = ""
    bank_name: str = ""
    description: str = ""
    query_text: str = ""
    needs_clarification: bool = False
    clarification_question: str = ""


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str = "fa"


class LLMProvider(Protocol):
    def parse_command(self, text: str, context: ParseContext) -> ParsedCommand: ...
    def answer_with_tools(self, question: str, context: ParseContext) -> Answer: ...


class SpeechProvider(Protocol):
    def transcribe(self, audio: bytes, mime: str) -> Transcript: ...


class TranscribeError(Exception):
    """Raised when a SpeechProvider cannot return a transcript.

    Caught by AssistantService.transcribe and surfaced as a 503
    ServiceUnavailableError — a downstream failure, not the client's fault.
    """


# --------------------------------------------------------------------------- FakeLLMProvider
_INCOME_KEYWORDS = ("درآمد", "فروش", "دریافتی", "گرفتم")
_EXPENSE_KEYWORDS = ("هزینه", "خرج", "پرداخت کردم", "خرید")
_TRANSFER_KEYWORDS = ("انتقال", "منتقل", "جابجایی", "برداشت به", "واریز به")
# v0.7.2.5: مطالبه / طلب / چک‌مانده … — «۵ میلیون از رضایی طلب دارم» used to
# fall through to unknown because none of the old debt keywords matched.
_DEBT_KEYWORDS = (
    "بدهی",
    "قرض",
    "وام",
    "نسیه",
    "بستانکار",
    "بدهکار",
    "مطالبه",
    "طلب",
    "طلب دارم",
    "طلبدارم",
    "بدهی دارم",
)
_SETTLE_KEYWORDS = ("تسویه", "پرداخت بدهی", "تسویه کردم", "تسویه کن")
_CHEQUE_KEYWORDS = ("چک", "چک")
_QUERY_KEYWORDS = ("چقدر", "چند", "لیست", "گزارش", "مانده", "موجودی", "وضعیت")
_CHEQUE_STATUS_KEYWORDS = ("وصول چک", "وصول شد", "برگشت چک", "برگشت خورد", "لغو چک")
_DIRECTION_PAYABLE = (
    "بدهکار",
    "قرض گرفتم",
    "وام گرفتم",
    "پرداخت کنم",
    "بدهی به",
    "بدهکارم",
    "بدهی دارم به",
    "به من بدهکار نیست",
)
_DIRECTION_RECEIVABLE = (
    "بستانکار",
    "طلب من",
    "قرض دادم",
    "وام دادم",
    "طلبم از",
    "طلب دارم",
    "طلبدارم",
    "به من بدهکار",
    "بدهکار است",
    "بدهکارش",
    "مطالبه از",
    "از .* طلب",
)
_CHEQUE_RECEIVED = ("دریافت کردم", "دریافت چک", "چک گرفتم", "چک به نفع", "دریافتی")
_CHEQUE_ISSUED = ("صادر", "دادم", "برای", "صادره")

# v0.7.2.5: party extraction for the debt word orders the old
# «برای X» pattern misses — «۲۰ میلیون به علی بدهکارم» (payable, party after
# «به»), «۵ میلیون از حسین طلب دارم» (receivable, party after «از»).
_DEBT_PARTY_PAYABLE_RE = re.compile(
    r"به\s+(?!من\b)(?P<pay>[^،,.]+?)\s+(?:بدهکارم|بدهکار هستم|بدهی دارم|بدهکار شد)"
)
_DEBT_PARTY_RECEIVABLE_RE = re.compile(
    r"از\s+(?P<rec>.+?)\s+(?:طلب دارم|طلبدارم|طلب داریم)"
)
# «X … به من بدهکار است» — X owes ME → receivable, party is the sentence head.
_DEBT_PARTY_OWES_ME_RE = re.compile(r"^(?P<head>[^،,.]+?)\s+(?:\S+\s+){0,6}?به\s+من\s+بدهکار")
# Trailing debt nouns that stick to a name extracted by «برای X …»: the
# extractor's boundary is a preposition, so «برای شرکت میهن ۵ میلیون بدهی»
# captures «شرکت میهن بدهی». Strip the noun; the amount is stripped after.
_TRAILING_DEBT_NOUN_RE = re.compile(
    r"\s+(?:بدهی|بدهیها|بدهی‌ها|قرض|وام|نسیه|مطالبه|طلبی|طلب دارم|طلبدارم)\s*$"
)

_AMOUNT_WORD_RE = re.compile(
    r"(?:\d+(?:[.,]\d+)?\s*(?:میلیون|میلیارد|هزار)?\s*(?:تومان|تومن|ریال)?"
    r"|(?:(?:(?<=\s)|(?<=^))(?:یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده|بیست|سی|چهل|پنجاه|شصت|هفتاد|هشتاد|نود"
    r"|صد|دویست|سیصد|پانصد|هفتصد|نهصد|هزار|میلیون|میلیارد|نیم|و)(?:\s+))+"
    r"(?:میلیون|میلیارد|هزار)?\s*(?:تومان|تومن|ریال)?)"
)

# A bare counter before the noun is not money: «یک چک ۵ میلیون تومانی»,
# «دو بدهی ۳ میلیون تومانی», «سه وام…». Stripped before amount extraction so
# _AMOUNT_WORD_RE cannot latch onto the counter instead of the real amount.
_COUNTER_NOUN_RE = re.compile(
    r"(?:(?<=\s)|(?<=^))(?:یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده|یازده|دوازده|\d+)\s+"
    r"(?=چک\b|بدهی\b|وام\b|قرض\b|صورت‌?حساب\b)"
)


def _strip_counter_nouns(norm: str) -> str:
    """Remove «یک/دو/… + چک/بدهی/وام» counters so they read as money contexts."""
    return _COUNTER_NOUN_RE.sub(" ", norm)


class FakeLLMProvider:
    """Deterministic rule-based intent classifier for CI/tests.

    Not a real NLU — it classifies by keyword and extracts raw substrings by
    regex. The deterministic parsers (amount/date/matching) do the real
    resolution afterwards, so even a rough intent + raw field is enough for the
    pipeline to produce a correct preview.
    """

    def parse_command(self, text: str, context: ParseContext) -> ParsedCommand:
        norm = normalize_persian(text)
        # counters («یک چک …») must not be read as the amount — strip first
        norm = _strip_counter_nouns(norm)

        # --- cheque status change ---
        for kw in _CHEQUE_STATUS_KEYWORDS:
            if kw in norm:
                return ParsedCommand(intent="update_cheque_status", raw_text=text, description=text)

        # --- cheque (only with a money expression; "چند چک دارم؟" → query) ---
        has_money = bool(_AMOUNT_WORD_RE.search(norm))
        if any(k in norm for k in _CHEQUE_KEYWORDS) and has_money:
            direction = ""
            if any(k in norm for k in _CHEQUE_ISSUED):
                direction = "issued"
            elif any(k in norm for k in _CHEQUE_RECEIVED):
                direction = "received"
            return ParsedCommand(
                intent="create_cheque",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                party_text=_extract_party_text(norm, context),
                bank_name=_extract_bank_name(norm),
                cheque_number=_extract_cheque_number(norm),
                direction=direction,
                description=text,
            )

        # --- settle debt ---
        if any(k in norm for k in _SETTLE_KEYWORDS):
            return ParsedCommand(
                intent="settle_debt",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                party_text=_extract_party_text(norm, context),
                account_text=_extract_account_text(norm, context),
            )

        # --- transfer ---
        if any(k in norm for k in _TRANSFER_KEYWORDS):
            return ParsedCommand(
                intent="create_transfer",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                account_text=_extract_account_text(norm, context),
                to_account_text=_extract_to_account_text(norm, context),
            )

        # --- debt (only with a money expression; "بدهی‌هایم چقدر است؟" → query) ---
        if any(k in norm for k in _DEBT_KEYWORDS) and has_money:
            direction = ""
            if any(k in norm for k in _DIRECTION_PAYABLE):
                direction = "payable"
            elif any(k in norm for k in _DIRECTION_RECEIVABLE):
                direction = "receivable"
            # v0.7.2.5: «X … به من بدهکار است» flips the direction — the OTHER
            # side owes, so it is money owed TO the user (receivable).
            owes_me = _DEBT_PARTY_OWES_ME_RE.search(norm)
            if owes_me:
                direction = "receivable"
            # v0.7.2.5: word orders the «برای X» extractor misses —
            # «۲۰ میلیون به علی بدهکارم» / «۵ میلیون از حسین طلب دارم».
            party_text = _extract_party_text(norm, context)
            if not party_text:
                if owes_me:
                    party_text = (owes_me.group("head") or "").strip()
                else:
                    pay_m = _DEBT_PARTY_PAYABLE_RE.search(norm)
                    rec_m = _DEBT_PARTY_RECEIVABLE_RE.search(norm)
                    if direction == "payable" and pay_m:
                        party_text = (pay_m.group("pay") or "").strip()
                    elif direction == "receivable" and rec_m:
                        party_text = (rec_m.group("rec") or "").strip()
            # Clean whatever we got: strip the amount, then a trailing debt
            # noun («شرکت میهن بدهی» → «شرکت میهن», «حسین طلب دارم» → «حسین»).
            party_text = _AMOUNT_WORD_RE.sub(" ", party_text or "").strip(" ،.")
            party_text = _TRAILING_DEBT_NOUN_RE.sub("", party_text).strip(" ،.")
            if not party_text:
                party_text = ""
            return ParsedCommand(
                intent="create_debt",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                party_text=party_text,
                direction=direction,
                description=text,
            )

        # --- income / expense ---
        if any(k in norm for k in _INCOME_KEYWORDS):
            return ParsedCommand(
                intent="create_income",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                party_text=_extract_party_text(norm, context),
                account_text=_extract_account_text(norm, context),
                category_text=_extract_category_text(norm, context, "income"),
                description=text,
            )
        if any(k in norm for k in _EXPENSE_KEYWORDS):
            return ParsedCommand(
                intent="create_expense",
                raw_text=text,
                amount_text=_extract_amount_text(norm),
                date_text=_extract_date_text(norm),
                party_text=_extract_party_text(norm, context),
                account_text=_extract_account_text(norm, context),
                category_text=_extract_category_text(norm, context, "expense"),
                description=text,
            )

        # --- query (only after all write intents are ruled out) ---
        if any(k in norm for k in _QUERY_KEYWORDS):
            return ParsedCommand(intent="query", raw_text=text, query_text=text)

        return ParsedCommand(intent="unknown", raw_text=text)

    def answer_with_tools(self, question: str, context: ParseContext) -> Answer:
        # FakeLLMProvider cannot answer arbitrary questions; the service layer
        # handles queries by calling read-only tools itself and composing text.
        return Answer(text="(پاسخ از ابزارهای فقط‌خواندنی ساخته می‌شود)", sources=())


class FakeSpeechProvider:
    """Deterministic speech provider for CI/tests: ignores the audio and returns
    a fixed transcript. Real Whisper (faster-whisper) is measured separately
    (docs/07 §7.6.1) and lives behind `SpeechProvider` in production."""

    def __init__(self, *, transcript: str = "۲۰ میلیون تومان درآمد فروش ثبت کن") -> None:
        self._transcript = transcript

    def transcribe(self, audio: bytes, mime: str) -> Transcript:
        del audio, mime  # unused — deterministic stub
        return Transcript(text=self._transcript, language="fa")


# --------------------------------------------------------------------------- helpers
def _extract_amount_text(norm: str) -> str:
    m = _AMOUNT_WORD_RE.search(norm)
    return m.group(0).strip() if m else ""


_DATE_RE = re.compile(
    r"(\d{1,4}[/\-]\d{1,2}[/\-]\d{1,2}"
    r"|\d{1,2}\s+(?:فروردین|اردیبهشت|خرداد|تیر|مرداد|شهریور|مهر|آبان|آذر|دی|بهمن|اسفند)\s+\d{2,4}"
    r"|امروز|دیروز|پریروز|فردا|پس\s*فردا"
    r"|(?:آخر|اول)\s*(?:این\s*)?ماه"
    r"|\d+\s*روز\s*(?:دیگه|بعد|پیش|قبل)"
    r"|ماه\s*(?:آینده|بعد|گذشته|قبل)"
    r"|هفته\s*(?:آینده|بعد|پیش|قبل))"
)


def _extract_date_text(norm: str) -> str:
    m = _DATE_RE.search(norm)
    return m.group(0).strip() if m else ""


def _extract_party_text(norm: str, context: ParseContext) -> str:
    # try "برای X" / "از X" / "به X" patterns first, but skip when X is an
    # account/daste reference ("از حساب ...", "از دسته ...").
    for pat in (
        r"برای\s+(.+?)(?:\s+(?:به|با|در|از)\s|[,.;]|$)",
        r"از\s+(.+?)(?:\s+(?:به|با|در)\s|[,.;]|$)",
    ):
        m = re.search(pat, norm)
        if m:
            candidate = m.group(1).strip().rstrip("،.")
            # skip account/category references
            if candidate.startswith("حساب") or candidate.startswith("دسته"):
                continue
            # strip trailing amount/date fragments and command verbs
            candidate = _AMOUNT_WORD_RE.sub("", candidate).strip()
            candidate = _DATE_RE.sub("", candidate).strip()
            # strip trailing verbs ("ثبت کن", "بساز", "تسویه کردم", etc.)
            candidate = re.sub(
                r"\s+(?:ثبت|بساز|کن|بزن|ایجاد|اضافه|تسویه|پرداخت|دریافت)"
                r"(?:\s+(?:کردم|کرد|کن|کنم|بزن|باشه))?\s*(?:کردم|کن)?\s*$",
                "",
                candidate,
            ).strip()
            # strip trailing direction words — «چک … از آقای محمدی دریافتی»
            # must yield the party «آقای محمدی», not «آقای محمدی دریافتی»
            candidate = re.sub(
                r"\s+(?:دریافتی|دریافت شد|دریافت کردم|صادره|صادر کردم|صادر شده)$", "", candidate
            ).strip()
            # v0.7.2.8: «از بدهی مریم را» / «از قرض علی» — the debt noun is
            # part of the command, not the person's name. Strip a LEADING
            # debt noun (with theattached را/را هم removed below) so the
            # settle/debt party is «مریم», not «بدهی مریم را».
            candidate = re.sub(
                r"^(?:از\s+)?(?:بدهی|قرض|وام|نسیه|بدهکاری|طلب|طلبکاری)\s+", "", candidate
            ).strip()
            # trailing object marker after a stripped debt noun («مریم را»)
            candidate = re.sub(r"\s+را\s*$", "", candidate).strip()
            if candidate and len(candidate) < 80:
                return candidate
    # fall back to matching a known party name
    for _pid, pname, _ptype in context.parties:
        if normalize_persian(pname) in norm:
            return pname
    return ""


def _extract_account_text(norm: str, context: ParseContext) -> str:
    for pat in (r"از\s+حساب\s+([^،.;]+)", r"به\s+حساب\s+([^،.;]+)", r"در\s+حساب\s+([^،.;]+)"):
        m = re.search(pat, norm)
        if m:
            cand = m.group(1).strip()
            # only strip trailing command verbs — NOT amounts (account names may
            # contain digits like "صندوق-2")
            cand = re.sub(r"\s+(?:ثبت|بساز|کن|بزن|ایجاد|اضافه|واریز|پرداخت).*$", "", cand).strip()
            if cand:
                return cand
    # match a known account name
    for aid, aname in context.accounts:
        if normalize_persian(aname) in norm:
            return aname
    return ""


def _extract_to_account_text(norm: str, context: ParseContext) -> str:
    m = re.search(r"(?:به|به حساب)\s+([^،.]+?)(?:\s+(?:مبلغ|به|از|در)\s|$)", norm)
    if m:
        cand = m.group(1).strip()
        if cand and len(cand) < 80:
            # strip amount fragments
            cand = _AMOUNT_WORD_RE.sub("", cand).strip()
            if cand:
                return cand
    return ""


def _extract_category_text(norm: str, context: ParseContext, kind: str) -> str:
    cats = context.categories_income if kind == "income" else context.categories_expense
    for _cid, cname in cats:
        if normalize_persian(cname) in norm:
            return cname
    # common expense categories by keyword
    if kind == "expense":
        for kw, cat in (("برق|آب|گاز|قبض", "قبوض"), ("اجاره", "اجاره"), ("حقوق", "حقوق و دستمزد")):
            if re.search(kw, norm):
                return cat
    return ""


def _extract_cheque_number(norm: str) -> str:
    m = re.search(r"شماره\s*چک\s*[:‌]?\s*(\d+)", norm)
    if m:
        return m.group(1)
    m = re.search(r"چک\s*(\d{6,})", norm)
    if m:
        return m.group(1)
    return ""


def _extract_bank_name(norm: str) -> str:
    banks = (
        "ملی",
        "ملت",
        "سپه",
        "تجارت",
        "صادرات",
        "کشاورزی",
        "رفاه",
        "مسکن",
        "پاسارگاد",
        "پارسیان",
        "سامان",
        "میهن",
    )
    for b in banks:
        if b in norm:
            return f"بانک {b}"
    return ""
