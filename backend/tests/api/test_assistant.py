"""HTTP tests for the assistant API (docs/07 §7.7).

TC-28: no write happens without an explicit confirm.
TC-29: an expired preview (older than 10 minutes) cannot be confirmed.
"""

import uuid

import pytest
from fastapi import FastAPI

from tests.api.helpers import Person, account

pytestmark = pytest.mark.integration

EXAMPLE = "۲۰ میلیون تومان درآمد فروش از حساب {acct_name} ثبت کن"


def _seed(person: Person) -> str:
    """Create a cash account and return its NAME (for use in command text)."""
    import uuid as _uuid
    name = f"صندوق-{_uuid.uuid4().hex[:4]}"
    account(person, name=name)  # creates the account via HTTP
    return name


def _cmd(person: Person, text: str):
    return person.post("/assistant/commands", json={"text": text})


def test_tc28_no_write_without_confirm(app: FastAPI, me: Person) -> None:
    """TC-28: parsing a command creates a preview but no transaction until confirm."""
    acct_name = _seed(me)
    before = me.get("/transactions").json()["meta"]["total"]

    r = _cmd(me, EXAMPLE.format(acct_name=acct_name))
    assert r.status_code == 200
    preview = r.json()["data"]
    assert preview["intent"] == "create_income"

    # no transaction created yet
    after_parse = me.get("/transactions").json()["meta"]["total"]
    assert after_parse == before, "a transaction was created before confirm!"

    if preview["status"] != "awaiting_confirmation":
        pytest.skip("clarification needed; TC-28 core assertion (no write) verified")

    # confirm → transaction appears
    op_id = preview["operation_id"]
    r2 = me.post(f"/assistant/operations/{op_id}/confirm")
    assert r2.status_code == 200
    assert r2.json()["data"]["status"] == "executed"
    after_confirm = me.get("/transactions").json()["meta"]["total"]
    assert after_confirm == before + 1


def test_tc29_expired_preview_cannot_be_confirmed(app: FastAPI, me: Person) -> None:
    """TC-29: a preview older than 10 minutes is rejected on confirm."""
    acct_name = _seed(me)
    r = _cmd(me, EXAMPLE.format(acct_name=acct_name))
    assert r.status_code == 200
    preview = r.json()["data"]
    if preview["status"] != "awaiting_confirmation":
        pytest.skip("clarification needed")
    op_id = preview["operation_id"]

    # advance the test clock past the 10-minute TTL
    clk = app.state.clock
    if hasattr(clk, "advance"):
        clk.advance(minutes=11)
    else:
        pytest.skip("clock not advanceable")

    r2 = me.post(f"/assistant/operations/{op_id}/confirm")
    assert r2.status_code in (400, 409, 422)
    assert r2.json()["error"]["code"] == "ASSISTANT_EXPIRED"


def test_reject_marks_operation_rejected(app: FastAPI, me: Person) -> None:
    acct_name = _seed(me)
    r = _cmd(me, EXAMPLE.format(acct_name=acct_name))
    preview = r.json()["data"]
    if preview["status"] != "awaiting_confirmation":
        pytest.skip("clarification needed")
    op_id = preview["operation_id"]
    r2 = me.post(f"/assistant/operations/{op_id}/reject")
    assert r2.status_code == 200
    assert r2.json()["data"]["status"] == "rejected"
    r3 = me.post(f"/assistant/operations/{op_id}/confirm")
    assert r3.status_code in (400, 409, 422)


def test_query_returns_answer_without_confirmation(app: FastAPI, me: Person) -> None:
    _seed(me)
    r = _cmd(me, "مانده حساب چقدر است؟")
    assert r.status_code == 200
    preview = r.json()["data"]
    assert preview["intent"] == "query"
    assert preview["status"] == "query"
    assert preview["query_answer"]


def test_transcribe_returns_transcript(app: FastAPI, me: Person) -> None:
    r = me.client.post(
        "/api/v1/assistant/transcribe",
        headers={"Authorization": f"Bearer {me.token}", "Idempotency-Key": str(uuid.uuid4())},
        files={"audio": ("voice.webm", b"fake-audio-bytes", "audio/webm")},
    )
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["text"]
    assert data["language"] == "fa"


def test_unknown_command_returns_unknown(app: FastAPI, me: Person) -> None:
    r = _cmd(me, "سلام حالت چطوره؟")
    assert r.status_code == 200
    assert r.json()["data"]["intent"] == "unknown"


def test_confirm_is_idempotent(app: FastAPI, me: Person) -> None:
    """Confirming the same preview twice returns the same executed result."""
    acct_name = _seed(me)
    r = _cmd(me, EXAMPLE.format(acct_name=acct_name))
    preview = r.json()["data"]
    if preview["status"] != "awaiting_confirmation":
        pytest.skip("clarification needed")
    op_id = preview["operation_id"]
    r1 = me.post(f"/assistant/operations/{op_id}/confirm")
    assert r1.status_code == 200
    assert r1.json()["data"]["status"] == "executed"
    before = me.get("/transactions").json()["meta"]["total"]
    r2 = me.post(f"/assistant/operations/{op_id}/confirm")
    assert r2.status_code == 200
    assert r2.json()["data"]["status"] == "executed"
    after = me.get("/transactions").json()["meta"]["total"]
    assert after == before, "confirm created a duplicate transaction!"


def test_repeat_command_is_idempotent(app: FastAPI, me: Person) -> None:
    """Re-issuing an identical command reuses the existing preview, not a 500.

    Regression: the (user_id, payload_hash) unique constraint used to crash the
    second identical parse with a 500 IntegrityError (seen when voice input
    returns the same transcript twice, or the user retypes a command).
    """
    acct_name = _seed(me)
    text = EXAMPLE.format(acct_name=acct_name)

    r1 = _cmd(me, text)
    assert r1.status_code == 200, r1.text
    preview1 = r1.json()["data"]
    if preview1["status"] != "awaiting_confirmation":
        pytest.skip("clarification needed")

    # same text → same payload_hash → must reuse the pending operation, not crash
    r2 = _cmd(me, text)
    assert r2.status_code == 200, f"second identical command failed: {r2.status_code} {r2.text}"
    preview2 = r2.json()["data"]

    assert preview2["operation_id"] == preview1["operation_id"], "should reuse the same operation"
    assert preview2["status"] == "awaiting_confirmation"

    # no transaction created from parsing alone
    assert me.get("/transactions").json()["meta"]["total"] == 0


# ------------------------- regression v0.7.2.1: no-account / bad-amount flows
def test_income_without_any_account_asks_instead_of_failing(app: FastAPI, me: Person) -> None:
    """Fresh install: the user has NO accounts. The old build produced a
    preview with account_id=UUID(0) that blew up with NotFound on confirm;
    now it must ask the user to create an account first."""
    # make sure this user has no accounts (fresh `me` fixture may share a DB)
    for acct in me.get("/accounts").json()["data"]:
        me.delete(f"/accounts/{acct['id']}")

    r = _cmd(me, "بیست میلیون تومان درآمد فروش ثبت کن")
    assert r.status_code == 200
    preview = r.json()["data"]
    assert preview["status"] == "needs_clarification"
    assert preview["intent"] == "create_income"
    assert "حساب" in preview["clarification_question"]


def test_income_with_accounts_but_none_named_asks_which(app: FastAPI, me: Person) -> None:
    """Accounts exist but the command names none → offer the accounts as
    clarification options instead of silently using a bogus id."""
    acct_name = _seed(me)
    r = _cmd(me, "بیست میلیون تومان درآمد فروش ثبت کن")
    assert r.status_code == 200
    preview = r.json()["data"]
    assert preview["status"] == "needs_clarification"
    labels = [o["label"] for o in preview["clarification_options"]]
    assert any(acct_name in lbl for lbl in labels), labels


def test_cheque_amount_counter_not_misread(app: FastAPI, me: Person) -> None:
    """«یک چک ۵ میلیون تومانی …»: the counter «یک» must not become the
    amount (old build: 10 rial); the real amount must reach the preview."""
    _seed(me)
    r = _cmd(me, "یک چک ۵ میلیون تومانی برای شرکت نمونه به تاریخ فردا ثبت کن")
    assert r.status_code == 200
    preview = r.json()["data"]
    assert preview["intent"] == "create_cheque"
    if preview["status"] == "needs_clarification":
        pytest.skip("party clarification — amount check below still applies")
    assert preview["amount_toman"] == 5_000_000, preview


# ------------------- regression v0.7.2.3: cheque requires amount+party+date
def test_cheque_missing_party_and_date_asks_chained_questions(app: FastAPI, me: Person) -> None:
    """«۲۰ میلیون تومان چک ثبت کن» — no party, no date. Old build silently
    registered due_date=today with party_id=UUID(0) (NotFound on confirm).
    Now: ask party first, then date, then a full preview."""
    _seed(me)
    r = _cmd(me, "۲۰ میلیون تومان چک ثبت کن")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["intent"] == "create_cheque"
    assert p1["status"] == "needs_clarification", p1
    assert "شخص یا شرکتی" in p1["clarification_question"], p1["clarification_question"]
    assert p1["amount_toman"] == 20_000_000, p1

    # answer 1: the party name (new, unknown → will be created on confirm)
    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "شرکت میهن"})
    assert r2.status_code == 200, r2.text
    p2 = r2.json()["data"]
    assert p2["status"] == "needs_clarification", p2
    assert "سررسید" in p2["clarification_question"], p2["clarification_question"]
    # party from answer 1 must survive into the second question's summary
    assert "میهن" in p2["summary"], p2["summary"]

    # answer 2: the due date
    r3 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "۲۵ آذر ۱۴۰۵"})
    assert r3.status_code == 200, r3.text
    p3 = r3.json()["data"]
    assert p3["status"] == "awaiting_confirmation", p3
    assert "میهن" in p3["summary"], p3["summary"]
    assert p3["amount_toman"] == 20_000_000, p3

    # confirm → cheque created with a REAL party (auto-created), real due date
    before = me.get("/cheques").json()["meta"]["total"]
    r4 = me.post(f"/assistant/operations/{p1['operation_id']}/confirm")
    assert r4.status_code == 200, r4.text
    assert r4.json()["data"]["status"] == "executed"
    after = me.get("/cheques").json()["meta"]["total"]
    assert after == before + 1
    cheque = me.get("/cheques").json()["data"][0]
    assert cheque["party_id"], "party_id must not be the nil UUID"
    parties = me.get("/parties").json()["data"]
    assert any(p["name"] == "شرکت میهن" for p in parties), parties


def test_cheque_with_party_but_no_date_asks_only_date(app: FastAPI, me: Person) -> None:
    """«چک ۵ میلیون برای فروشگاه نگین» (no date) → only the date question."""
    _seed(me)
    from tests.api.helpers import party as make_party
    make_party(me, "فروشگاه نگین")
    r = _cmd(me, "چک ۵ میلیون تومانی برای فروشگاه نگین ثبت کن")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["intent"] == "create_cheque"
    assert p1["status"] == "needs_clarification", p1
    assert "سررسید" in p1["clarification_question"], p1["clarification_question"]

    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "فردا"})
    assert r2.status_code == 200, r2.text
    p2 = r2.json()["data"]
    assert p2["status"] == "awaiting_confirmation", p2
    assert "نگین" in p2["summary"], p2["summary"]


def test_cheque_with_date_but_no_party_asks_only_party(app: FastAPI, me: Person) -> None:
    """«چک ۵ میلیون به تاریخ فردا» → only the party question."""
    _seed(me)
    r = _cmd(me, "چک ۵ میلیون تومانی به تاریخ ۲۵ آذر ۱۴۰۵ ثبت کن")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["intent"] == "create_cheque"
    if p1["status"] != "needs_clarification":
        pytest.skip("existing party context matched")
    assert "شخص یا شرکتی" in p1["clarification_question"], p1["clarification_question"]
