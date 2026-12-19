"""Regression tests for the v0.7.2.8 FrozenInstanceError fix.

v0.7.2.3–v0.7.2.7 bug: inside AssistantService.answer() the closure
`_resolve_with` assigned to `parsed.party_text` / `parsed.direction`, but
ParsedCommand is a FROZEN dataclass → dataclasses.FrozenInstanceError →
the generic handler returned 500 «خطای پیش‌بینی‌نشده‌ای رخ داد» for EVERY
command that went through a clarification question (cheque party/date,
debt direction, ambiguous account, missing category…).

The existing chained-clarification tests in this file cover the same
routes but were silently skipped without PostgreSQL/Redis — which is
exactly how this regression shipped. These tests focus on the crash
sites so a failure is unmissable.
"""

import pytest
from fastapi import FastAPI

from tests.api.helpers import Person, account, party as make_party

pytestmark = pytest.mark.integration


def _seed(person: Person) -> str:
    import uuid as _uuid
    name = f"صندوق-{_uuid.uuid4().hex[:4]}"
    account(person, name=name)
    return name


def _cmd(person: Person, text: str):
    return person.post("/assistant/commands", json={"text": text})


def test_v0_7_2_8_answer_party_round_no_500(app: FastAPI, me: Person) -> None:
    """Answering the cheque-party question must never 500 (FrozenInstanceError)."""
    _seed(me)
    r = _cmd(me, "۲۰ میلیون تومان چک ثبت کن")
    assert r.status_code == 200
    p1 = r.json()["data"]
    if p1["status"] != "needs_clarification":
        pytest.skip("no party question on this input")
    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "شرکت میهن"})
    assert r2.status_code == 200, (
        f"answer crashed: {r2.status_code} {r2.text[:200]} — "
        "regression of the v0.7.2.8 FrozenInstanceError fix"
    )
    p2 = r2.json()["data"]
    assert p2["status"] in ("needs_clarification", "awaiting_confirmation")


def test_v0_7_2_8_answer_direction_round_no_500(app: FastAPI, me: Person) -> None:
    """Answering the settle-debt direction question (option value, not text)
    hits the second assignment site (parsed.direction)."""
    _seed(me)
    make_party(me, "حسین")
    r = _cmd(me, "۲ میلیون تومان از بدهی حسین را با حساب صندوق پرداخت کردم")
    assert r.status_code == 200
    p1 = r.json()["data"]
    if p1["status"] != "needs_clarification":
        pytest.skip("no direction question on this input")
    # the UI sends the option VALUE for direction questions
    opts = p1.get("clarification_options") or []
    answer = None
    for o in opts:
        val = o.get("value") or o.get("label")
        if val in ("payable", "receivable"):
            answer = val
            break
    if answer is None:
        pytest.skip(f"options carry no payable/receivable value: {opts}")
    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": answer})
    assert r2.status_code == 200, (
        f"answer crashed: {r2.status_code} {r2.text[:200]} — "
        "regression of the v0.7.2.8 FrozenInstanceError fix"
    )


def test_v0_7_2_8_full_chain_party_then_date_then_confirm(app: FastAPI, me: Person) -> None:
    """The user-visible scenario end to end: bare cheque → party question →
    date question → confirm executes (no 500 anywhere)."""
    _seed(me)
    r = _cmd(me, "۲۰ میلیون تومان چک ثبت کن")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["status"] == "needs_clarification", p1

    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "شرکت میهن"})
    assert r2.status_code == 200, r2.text[:200]
    p2 = r2.json()["data"]
    assert p2["status"] == "needs_clarification", p2
    assert "میهن" in p2["summary"], p2["summary"]

    r3 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                 json={"answer": "۲۵ آذر ۱۴۰۵"})
    assert r3.status_code == 200, r3.text[:200]
    p3 = r3.json()["data"]
    assert p3["status"] == "awaiting_confirmation", p3

    r4 = me.post(f"/assistant/operations/{p1['operation_id']}/confirm")
    assert r4.status_code == 200, r4.text[:200]
    assert r4.json()["data"]["status"] == "executed"


def test_v0_7_2_8_debt_with_new_party_confirms(app: FastAPI, me: Person) -> None:
    """«۳ میلیون تومان از مریم طلب دارم» — مریم is NOT an existing party.
    v0.7.2.8: confirm must auto-create the party (like cheques) instead of
    returning 404 NOT_FOUND."""
    _seed(me)
    r = _cmd(me, "۳ میلیون تومان از مریم طلب دارم")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["intent"] == "create_debt", p1
    if p1["status"] == "needs_clarification":
        # direction question → answer receivable (طلب)
        r1 = me.post(f"/assistant/operations/{p1['operation_id']}/answer",
                     json={"answer": "receivable"})
        assert r1.status_code == 200, r1.text[:200]
    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/confirm")
    assert r2.status_code == 200, (
        f"confirm failed: {r2.status_code} {r2.text[:200]} — "
        "regression of the v0.7.2.8 new-party debt fix"
    )
    assert r2.json()["data"]["status"] == "executed"
    parties = me.get("/parties").json()["data"]
    assert any(p["name"] == "مریم" for p in parties), parties


def test_v0_7_2_8_settle_debt_party_extraction(app: FastAPI, me: Person) -> None:
    """«از بدهی مریم را … تسویه کردم» — the party must be «مریم», not
    «بدهی مریم را» (which matched nobody → ASSISTANT_NO_DEBT)."""
    acct_name = _seed(me)
    make_party(me, "مریم")
    # create a debt for مریم first (known party → no direction question:
    # «طلب دارم» carries the direction)
    r0 = _cmd(me, "۳ میلیون تومان از مریم طلب دارم")
    assert r0.status_code == 200
    p0 = r0.json()["data"]
    if p0["status"] == "awaiting_confirmation":
        me.post(f"/assistant/operations/{p0['operation_id']}/confirm")
    else:
        pytest.skip("clarification needed in seed step")

    r = _cmd(me, "۱ میلیون تومان از بدهی مریم را با حساب " + acct_name + " تسویه کردم")
    assert r.status_code == 200
    p1 = r.json()["data"]
    assert p1["intent"] == "settle_debt", p1
    if p1["status"] == "needs_clarification":
        pytest.skip(f"account clarification: {p1['clarification_question']}")
    assert p1["status"] == "awaiting_confirmation", p1
    assert p1["party"]["name"] == "مریم", p1
    r2 = me.post(f"/assistant/operations/{p1['operation_id']}/confirm")
    assert r2.status_code == 200, r2.text[:200]
    assert r2.json()["data"]["status"] == "executed"
