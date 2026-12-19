"""≥60 Persian command fixtures tested through the FakeLLMProvider pipeline.

These verify intent classification + raw field extraction without touching the
database. The deterministic parsers (amount/date/matching) are exercised by the
service-level and HTTP tests.
"""

import pytest

from app.assistant.providers import FakeLLMProvider, ParseContext

# shared sample context: names the LLM sees (no balances)
CTX = ParseContext(
    accounts=(
        ("a1", "صندوق"),
        ("a2", "بانک ملت"),
        ("a3", "پوز"),
    ),
    parties=(
        ("p1", "شرکت میهن", "company"),
        ("p2", "آقای محمدی", "person"),
        ("p3", "حسین رضایی", "person"),
        ("p4", "فروشگاه نگین", "company"),
    ),
    categories_income=(
        ("c1", "فروش"),
        ("c2", "سایر درآمدها"),
    ),
    categories_expense=(
        ("c3", "خرید کالا"),
        ("c4", "اجاره"),
        ("c5", "حقوق و دستمزد"),
        ("c6", "قبوض"),
        ("c7", "حمل‌ونقل"),
        ("c8", "تعمیر و نگهداری"),
    ),
)

# (command, expected_intent) — at least 60
COMMANDS = [
    # --- income (12) ---
    ("۲۰ میلیون تومان درآمد فروش از حساب صندوق ثبت کن", "create_income"),
    ("۵ میلیون از حساب بانک ملت درآمد داشتم", "create_income"),
    ("درآمد ۳۵۰ هزار تومن فروش در صندوق", "create_income"),
    ("۱.۵ میلیارد تومان درآمد از بانک ملت", "create_income"),
    ("دو و نیم میلیون درآمد فروش در صندوق", "create_income"),
    ("صد و پنجاه هزار تومان درآمد در بانک ملت", "create_income"),
    ("۳ میلیون تومان درآمد از پوز", "create_income"),
    ("بیست میلیون تومان درآمد فروش از صندوق", "create_income"),
    ("12 میلیون تومان درآمد سایر درآمدها در صندوق", "create_income"),
    ("هفت میلیون درآمد از بانک ملت", "create_income"),
    ("400 هزار تومن درآمد فروش در پوز", "create_income"),
    ("نه میلیون تومان درآمد از صندوق", "create_income"),
    # --- expense (12) ---
    ("هزینه برق ۳۵۰ هزار تومن از صندوق", "create_expense"),
    ("خرج ۲ میلیون تومان قبوض از بانک ملت", "create_expense"),
    ("هزینه اجاره ۵ میلیون تومان از صندوق", "create_expense"),
    ("حقوق ۸ میلیون تومان از بانک ملت پرداخت کردم", "create_expense"),
    ("خرید کالا ۱.۲ میلیون تومن از صندوق", "create_expense"),
    ("هزینه حمل‌ونقل ۴۰۰ هزار تومان از پوز", "create_expense"),
    ("خرج ۳ میلیون تومان تعمیر و نگهداری از صندوق", "create_expense"),
    ("هزینه ۵۰۰ هزار تومن قبوض از بانک ملت", "create_expense"),
    ("پرداخت کردم ۲ میلیون تومان اجاره از صندوق", "create_expense"),
    ("خرید کالا ۱۵ میلیون تومان از بانک ملت", "create_expense"),
    ("هزینه ۶۰۰ هزار تومن حمل‌ونقل از صندوق", "create_expense"),
    ("خرج ۹ میلیون تومان حقوق و دستمزد از بانک ملت", "create_expense"),
    # --- transfer (6) ---
    ("۵ میلیون تومان از صندوق به بانک ملت انتقال بده", "create_transfer"),
    ("انتقال ۲ میلیون تومان از بانک ملت به صندوق", "create_transfer"),
    ("۳ میلیون تومان از صندوق به پوز منتقل کن", "create_transfer"),
    ("جابجایی ۱ میلیون تومان از بانک ملت به پوز", "create_transfer"),
    ("۴ میلیون تومان از پوز به صندوق انتقال", "create_transfer"),
    ("منتقل کن ۲.۵ میلیون تومان از صندوق به بانک ملت", "create_transfer"),
    # --- debt (8) ---
    ("بدهی ۱۰ میلیون تومان به شرکت میهن ثبت کن", "create_debt"),
    ("قرض گرفتم ۵ میلیون تومان از آقای محمدی", "create_debt"),
    ("وام ۲۰ میلیون تومان از بانک ملت گرفتم", "create_debt"),
    ("بدهکار ۳ میلیون تومان به حسین رضایی", "create_debt"),
    ("بستانکار ۸ میلیون تومان از فروشگاه نگین", "create_debt"),
    ("قرض دادم ۴ میلیون تومان به آقای محمدی", "create_debt"),
    ("نسیه ۱۲ میلیون تومان خرید از شرکت میهن", "create_debt"),
    ("بدهی ۶ میلیون تومان به فروشگاه نگین", "create_debt"),
    # --- settle debt (4) ---
    ("بدهی شرکت میهن را ۵ میلیون تومان از صندوق تسویه کن", "settle_debt"),
    ("تسویه ۳ میلیون تومان از بدهی آقای محمدی از بانک ملت", "settle_debt"),
    ("پرداخت بدهی ۲ میلیون تومان به حسین رضایی از صندوق", "settle_debt"),
    ("تسویه کردم ۴ میلیون تومان از بدهی فروشگاه نگین از بانک ملت", "settle_debt"),
    # --- cheque (8) ---
    ("یک چک ۲۰ میلیون تومانی برای شرکت میهن به تاریخ ۲۵ آذر ۱۴۰۵ ثبت کن", "create_cheque"),
    ("چک ۵ میلیون تومانی از آقای محمدی دریافتی فردا", "create_cheque"),
    ("چک صادره ۱۰ میلیون تومان برای فروشگاه نگین سررسید فردا", "create_cheque"),
    ("ثبت چک ۸ میلیون تومانی از حسین رضایی به تاریخ فردا", "create_cheque"),
    ("چک ۱۵ میلیون تومانی برای شرکت میهن صادره", "create_cheque"),
    ("چک دریافتی ۳ میلیون تومان از آقای محمدی", "create_cheque"),
    ("یک چک ۲ میلیون تومانی برای فروشگاه نگین", "create_cheque"),
    ("چک ۱۲ میلیون تومانی از شرکت میهن", "create_cheque"),
    # --- query (8) ---
    ("مانده حساب چقدر است؟", "query"),
    ("چقدر پول دارم؟", "query"),
    ("موجودی کل چقدر است؟", "query"),
    ("بدهی‌هایم چقدر است؟", "query"),
    ("مطالبات من چقدر است؟", "query"),
    ("وضعیت مالی من چطور است؟", "query"),
    ("گزارش ماهانه نشان بده", "query"),
    ("چند تا چک سررسید دارم؟", "query"),
    # --- unknown (4) ---
    ("سلام حالت چطوره؟", "unknown"),
    ("امروز هوا خوب است", "unknown"),
    ("متوجه نشدم", "unknown"),
    ("یک قهوه لطفاً", "unknown"),
]

assert len(COMMANDS) >= 60, f"need ≥60 commands, have {len(COMMANDS)}"


@pytest.mark.parametrize(("command", "expected_intent"), COMMANDS)
def test_command_intent(command: str, expected_intent: str) -> None:
    parsed = FakeLLMProvider().parse_command(command, CTX)
    assert parsed.intent == expected_intent, (
        f"{command!r}: expected {expected_intent}, got {parsed.intent}"
    )


def test_command_count_is_at_least_60() -> None:
    """docs/07 §7.7 requires a fixed set of ≥60 Persian commands."""
    assert len(COMMANDS) >= 60


# --- amount extraction for money-bearing commands ---
@pytest.mark.parametrize(
    ("command", "expected_toman"),
    [
        ("۲۰ میلیون تومان درآمد فروش از حساب صندوق ثبت کن", 20_000_000),
        ("هزینه برق ۳۵۰ هزار تومن از صندوق", 350_000),
        ("دو و نیم میلیون درآمد فروش در صندوق", 2_500_000),
        ("چک ۵ میلیون تومانی از آقای محمدی دریافتی فردا", 5_000_000),
    ],
)
def test_command_amount_extraction(command: str, expected_toman: int) -> None:
    parsed = FakeLLMProvider().parse_command(command, CTX)
    assert parsed.amount_text, f"no amount_text extracted from {command!r}"
    from app.assistant.amount_parser import parse_amount_to_rial

    assert parse_amount_to_rial(parsed.amount_text) == expected_toman * 10


# ---------------------------------------------- regression: counter nouns (v0.7.2.1)
# «یک/دو/… + چک/بدهی/وام» is a counter, not money: the amount regex used to
# latch onto it («یک چک ۵ میلیون تومانی…» → amount "یک" → 10 rial).
@pytest.mark.parametrize(
    ("command", "expected_amount"),
    [
        ("یک چک ۵ میلیون تومانی برای شرکت میهن به تاریخ فردا ثبت کن", "5 میلیون تومان"),
        ("یک چک ۲۰ میلیون تومانی برای فروشگاه نگین", "20 میلیون تومان"),
        ("دو چک ۳ میلیون تومانی از آقای محمدی", "3 میلیون تومان"),
    ],
)
def test_counter_noun_not_read_as_amount(command: str, expected_amount: str) -> None:
    parsed = FakeLLMProvider().parse_command(command, CTX)
    assert parsed.intent == "create_cheque", command
    assert parsed.amount_text == expected_amount, command


# ------------------- v0.7.2.1 regression: cheque counter vs. real amount
@pytest.mark.parametrize(
    "command",
    [
        "یک چک ۵ میلیون تومانی برای شرکت میهن به تاریخ فردا ثبت کن",
        "یک چک ۲۰ میلیون تومانی برای فروشگاه نگین به تاریخ ۲۵ آذر ۱۴۰۵ ثبت کن",
        "دو چک ۳ میلیون تومانی از آقای محمدی دریافت کردم",
    ],
)
def test_cheque_counter_is_not_the_amount(command: str) -> None:
    """«یک چک …»: the counter must not be extracted as the amount (the old
    regex produced amount_text="یک" → 10 rial)."""
    parsed = FakeLLMProvider().parse_command(command, CTX)
    assert parsed.intent == "create_cheque", command
    assert parsed.amount_text not in ("", "یک", "دو"), command
    assert "میلیون" in parsed.amount_text, command
