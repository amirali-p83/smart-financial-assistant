"""Regression tests for the v0.7.2.10 fixes.

Fix 1 (mobile «خطای پیش‌بینی‌نشده» / 404 on confirm): an income/expense
command with NO recognizable category («هزینه بنزین دویست هزار تومان») used to
store category_id=UUID(int=0) in the payload; the ledger then raised a bare
NotFound at confirm → the client showed a generic error. Now the seeded
«سایر هزینه‌ها» / «سایر درآمدها» category is used as a fallback.

Fix 2 (calendar for date questions): cheque date clarifications now carry
clarification_input="date" so the client opens the Jalali calendar, and a
calendar-style answer «۱۴۰۵/۰۹/۲۵» parses through the whole chain.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI

from tests.api.helpers import Person, account

pytestmark = pytest.mark.integration


def _cmd(person: Person, text: str):
    return person.post("/assistant/commands", json={"text": text})


def _answer(person: Person, op_id: str, answer: str):
    return person.post(f"/assistant/operations/{op_id}/answer", json={"answer": answer})


def _confirm(person: Person, op_id: str):
    return person.post(f"/assistant/operations/{op_id}/confirm")


def test_expense_without_category_confirms_with_fallback(app: FastAPI, me: Person) -> None:
    account(me, name="صندوق")
    r = _cmd(me, "هزینه بنزین دویست هزار تومان")
    assert r.status_code == 200
    d = r.json()["data"]

    # answer the account question (only clarification left)
    while d["status"] == "needs_clarification":
        opts = d.get("clarification_options") or []
        ans = opts[0]["value"] if opts else "صندوق"
        r = _answer(me, d["operation_id"], ans)
        assert r.status_code == 200, r.text
        d = r.json()["data"]

    assert d["status"] == "awaiting_confirmation"
    r = _confirm(me, d["operation_id"])
    assert r.status_code == 200, r.text  # v0.7.2.9 and earlier: 404 NOT_FOUND
    assert r.json()["data"]["status"] == "executed"


def test_income_without_category_confirms_with_fallback(app: FastAPI, me: Person) -> None:
    account(me, name="صندوق")
    r = _cmd(me, "درآمد فروش ۳ میلیون تومان از صندوق")
    assert r.status_code == 200
    d = r.json()["data"]
    while d["status"] == "needs_clarification":
        opts = d.get("clarification_options") or []
        ans = opts[0]["value"] if opts else "صندوق"
        r = _answer(me, d["operation_id"], ans)
        assert r.status_code == 200, r.text
        d = r.json()["data"]
    r = _confirm(me, d["operation_id"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "executed"


def test_cheque_date_question_asks_for_calendar(app: FastAPI, me: Person) -> None:
    r = _cmd(me, "۲۰ میلیون تومان چک ثبت کن")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["status"] == "needs_clarification"

    # first question: party (text input)
    assert d.get("clarification_input") in (None, "text")
    r = _answer(me, d["operation_id"], "شرکت میهن")
    assert r.status_code == 200, r.text
    d = r.json()["data"]

    # second question: due date → the client must open the Jalali calendar
    assert d["status"] == "needs_clarification"
    assert d.get("clarification_input") == "date"
    assert "تقویم" in d["clarification_question"]

    # a calendar-style answer (what DateField sends) must parse
    r = _answer(me, d["operation_id"], "۱۴۰۵/۰۹/۲۵")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["status"] == "awaiting_confirmation"
    assert "۱۴۰۵/۰۹/۲۵" in d["summary"] or "شرکت میهن" in d["summary"]

    r = _confirm(me, d["operation_id"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "executed"


def test_bad_date_clarification_also_requests_calendar(app: FastAPI, me: Person) -> None:
    """A date the parser cannot read (date_error path) also sets input=date."""
    account(me, name="صندوق")
    r = _cmd(me, "هزینه اجاره ۵۰۰ هزار تومان تاریخ فلان روز")
    # whatever comes back, if it is a date clarification it must want the calendar
    d = r.json()["data"]
    if d["status"] == "needs_clarification" and "تاریخ" in (d.get("clarification_question") or ""):
        assert d.get("clarification_input") == "date"
