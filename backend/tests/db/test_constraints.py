"""Database-level guarantees (docs/03-data-model.md §3.5), tested with raw SQL.

These prove that the rules hold even if application code has a bug.
"""

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from app.domain.money import MAX_AMOUNT_RIAL
from tests.db.helpers import (
    new_account,
    new_category,
    new_cheque,
    new_debt,
    new_entry,
    new_party,
    new_tx,
    new_user,
    post_transfer,
    post_tx,
    uid,
)

pytestmark = pytest.mark.integration

Scenario = Callable[[Connection], object]


def rejected(engine: Engine, scenario: Scenario) -> None:
    """The scenario must be refused by the database (immediately or at COMMIT)."""
    with pytest.raises(IntegrityError), engine.begin() as conn:
        scenario(conn)


def accepted(engine: Engine, scenario: Scenario) -> None:
    with engine.begin() as conn:
        scenario(conn)


# --------------------------------------------------------------------- INV-06: amounts


@pytest.mark.parametrize("bad", [0, -5, MAX_AMOUNT_RIAL + 1])
def test_inv06_transaction_amount_must_be_in_range(clean_engine: Engine, bad: int) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_tx(conn, user, "transfer", bad)

    rejected(clean_engine, scenario)


@pytest.mark.parametrize("bad", [0, MAX_AMOUNT_RIAL + 1, -MAX_AMOUNT_RIAL - 1])
def test_inv06_ledger_entry_amount_must_be_nonzero_and_in_range(
    clean_engine: Engine, bad: int
) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        account = new_account(conn, user)
        tx = new_tx(conn, user, "transfer", 100)
        new_entry(conn, user, tx, account, bad)

    rejected(clean_engine, scenario)


def test_inv06_maximum_amount_is_accepted(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        post_transfer(conn, user, new_account(conn, user), new_account(conn, user), MAX_AMOUNT_RIAL)

    accepted(clean_engine, scenario)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO accounts (user_id, name, type, opening_balance_rial) VALUES (:u,'a','cash',-1)",
        "INSERT INTO accounts (user_id, name, type, opening_balance_rial) VALUES (:u,'a','cash',10000000000001)",
        "INSERT INTO accounts (user_id, name, type) VALUES (:u,'   ','cash')",
        "INSERT INTO accounts (user_id, name, type) VALUES (:u,'a','crypto')",
        "INSERT INTO categories (user_id, name, kind) VALUES (:u,'a','other')",
        "INSERT INTO parties (user_id, name, type) VALUES (:u,'a','robot')",
    ],
)
def test_inv06_reference_data_checks(clean_engine: Engine, sql: str) -> None:
    def scenario(conn: Connection) -> None:
        conn.execute(text(sql), {"u": new_user(conn)})

    rejected(clean_engine, scenario)


# ------------------------------------------------------------ transaction header checks


def test_income_and_expense_require_a_category(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_tx(conn, user, "income", 100, auto_category=False)

    rejected(clean_engine, scenario)


def test_transfer_must_not_have_a_category(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_tx(conn, user, "transfer", 100, category=new_category(conn, user))

    rejected(clean_engine, scenario)


def test_reversal_requires_link_and_link_requires_reversal(clean_engine: Engine) -> None:
    def reversal_without_link(conn: Connection) -> None:
        new_tx(conn, new_user(conn), "reversal", 100)

    def link_without_reversal(conn: Connection) -> None:
        user = new_user(conn)
        account = new_account(conn, user)
        original = post_tx(conn, user, "income", 100, account, 100)
        new_tx(conn, user, "income", 100, reverses=original)

    rejected(clean_engine, reversal_without_link)
    rejected(clean_engine, link_without_reversal)


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "voided", "voided_at": None},
        {"status": "posted", "voided_at": "2026-10-02T00:00:00Z"},
    ],
)
def test_void_status_and_timestamp_must_agree(clean_engine: Engine, extra: dict[str, Any]) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_tx(conn, user, "transfer", 100, **extra)

    rejected(clean_engine, scenario)


# ------------------------------------------------------ INV-05: users never cross-reference


def test_inv05_ledger_entry_cannot_use_another_users_account(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        owners_account = new_account(conn, owner)
        tx = new_tx(conn, intruder, "income", 100)
        new_entry(conn, intruder, tx, owners_account, 100)

    rejected(clean_engine, scenario)


@pytest.mark.parametrize("target", ["category", "party"])
def test_inv05_transaction_cannot_reference_another_users_data(
    clean_engine: Engine, target: str
) -> None:
    def scenario(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        if target == "category":
            new_tx(conn, intruder, "income", 100, category=new_category(conn, owner))
        else:
            new_tx(conn, intruder, "transfer", 100, party_id=new_party(conn, owner))

    rejected(clean_engine, scenario)


def test_inv05_debt_cheque_and_settlement_cannot_reference_foreign_rows(
    clean_engine: Engine,
) -> None:
    def debt_with_foreign_party(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        new_debt(conn, intruder, new_party(conn, owner))

    def cheque_with_foreign_debt(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        debt = new_debt(conn, owner, new_party(conn, owner))
        new_cheque(conn, intruder, new_party(conn, intruder), debt=debt)

    def cheque_with_foreign_account(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        new_cheque(conn, intruder, new_party(conn, intruder), acc=new_account(conn, owner))

    def settlement_on_foreign_debt(conn: Connection) -> None:
        owner, intruder = new_user(conn), new_user(conn)
        debt = new_debt(conn, owner, new_party(conn, owner))
        account = new_account(conn, intruder)
        tx = post_tx(conn, intruder, "debt_settlement", 100, account, -100)
        conn.execute(
            text(
                "INSERT INTO debt_settlements (user_id, debt_id, account_id, transaction_id, "
                "amount_rial, paid_on) VALUES (:u, :d, :a, :t, 100, '2026-10-01')"
            ),
            {"u": intruder, "d": debt, "a": account, "t": tx},
        )

    for scenario in (
        debt_with_foreign_party,
        cheque_with_foreign_debt,
        cheque_with_foreign_account,
        settlement_on_foreign_debt,
    ):
        rejected(clean_engine, scenario)


def test_inv05_same_user_references_are_accepted(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        account = new_account(conn, user)
        post_tx(conn, user, "income", 100, account, 100)
        debt = new_debt(conn, user, new_party(conn, user))
        new_cheque(conn, user, new_party(conn, user), debt=debt, acc=account)

    accepted(clean_engine, scenario)


# -------------------------------------------- INV-03: ledger consistency (checked at COMMIT)


def test_inv03_valid_transfer_income_expense_are_accepted(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        a, b = new_account(conn, user), new_account(conn, user)
        post_transfer(conn, user, a, b, 500)
        post_tx(conn, user, "income", 700, a, 700)
        post_tx(conn, user, "expense", 300, b, -300)

    accepted(clean_engine, scenario)


def _bad_transfer(entries: list[int], amount: int = 100) -> Scenario:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        accounts = [new_account(conn, user) for _ in entries]
        tx = new_tx(conn, user, "transfer", amount)
        for account, value in zip(accounts, entries, strict=True):
            new_entry(conn, user, tx, account, value)

    return scenario


@pytest.mark.parametrize(
    "entries",
    [
        [-100, 90],  # does not sum to zero
        [100],  # single entry
        [-100, 100, 0 + 1, -1],  # four entries
        [-50, 50],  # opposite but not the transaction amount
        [100, 100],  # same sign
    ],
)
def test_inv03_invalid_transfers_are_rejected_at_commit(
    clean_engine: Engine, entries: list[int]
) -> None:
    rejected(clean_engine, _bad_transfer(entries))


def test_inv03_transaction_without_entries_is_rejected(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        new_tx(conn, new_user(conn), "transfer", 100)

    rejected(clean_engine, scenario)


@pytest.mark.parametrize(
    ("kind", "entries"),
    [
        ("income", [100, 100]),  # two entries
        ("income", [-100]),  # wrong sign
        ("expense", [100]),  # wrong sign
        ("income", [50]),  # entry differs from amount
        ("debt_settlement", [100, -100]),  # more than one entry
    ],
)
def test_inv03_single_entry_kinds_are_validated(
    clean_engine: Engine, kind: str, entries: list[int]
) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        tx = new_tx(conn, user, kind, 100)
        for value in entries:
            new_entry(conn, user, tx, new_account(conn, user), value)

    rejected(clean_engine, scenario)


def test_inv03_reversal_must_mirror_the_original(clean_engine: Engine) -> None:
    def valid(conn: Connection) -> None:
        user = new_user(conn)
        a, b = new_account(conn, user), new_account(conn, user)
        original = post_transfer(conn, user, a, b, 100)
        reversal = new_tx(conn, user, "reversal", 100, reverses=original)
        new_entry(conn, user, reversal, a, 100)
        new_entry(conn, user, reversal, b, -100)

    def wrong_account(conn: Connection) -> None:
        user = new_user(conn)
        a, b, c = (new_account(conn, user) for _ in range(3))
        original = post_transfer(conn, user, a, b, 100)
        reversal = new_tx(conn, user, "reversal", 100, reverses=original)
        new_entry(conn, user, reversal, a, 100)
        new_entry(conn, user, reversal, c, -100)

    def wrong_amount(conn: Connection) -> None:
        user = new_user(conn)
        a = new_account(conn, user)
        original = post_tx(conn, user, "income", 100, a, 100)
        reversal = new_tx(conn, user, "reversal", 100, reverses=original)
        new_entry(conn, user, reversal, a, -90)

    def same_direction(conn: Connection) -> None:
        user = new_user(conn)
        a = new_account(conn, user)
        original = post_tx(conn, user, "income", 100, a, 100)
        reversal = new_tx(conn, user, "reversal", 100, reverses=original)
        new_entry(conn, user, reversal, a, 100)

    accepted(clean_engine, valid)
    for scenario in (wrong_account, wrong_amount, same_direction):
        rejected(clean_engine, scenario)


def test_a_transaction_can_be_reversed_only_once(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        a = new_account(conn, user)
        original = post_tx(conn, user, "income", 100, a, 100)
        for _ in range(2):
            reversal = new_tx(conn, user, "reversal", 100, reverses=original)
            new_entry(conn, user, reversal, a, -100)

    rejected(clean_engine, scenario)


# ------------------------------------------------- T-09: nothing is deleted or rewritten


@pytest.fixture
def committed(clean_engine: Engine) -> dict[str, str]:
    """A committed set of rows covering every protected table."""
    ids: dict[str, str] = {}
    with clean_engine.begin() as conn:
        user = ids["user"] = new_user(conn)
        account = ids["account"] = new_account(conn, user)
        party = new_party(conn, user)
        ids["income"] = post_tx(conn, user, "income", 1000, account, 1000)
        ids["entry"] = conn.execute(
            text("SELECT id FROM ledger_entries WHERE transaction_id = :t"), {"t": ids["income"]}
        ).scalar_one()
        ids["debt"] = new_debt(conn, user, party, original=1000)
        settlement_tx = post_tx(conn, user, "debt_settlement", 100, account, -100)
        ids["settlement"] = uid()
        conn.execute(
            text(
                "INSERT INTO debt_settlements (id, user_id, debt_id, account_id, transaction_id, "
                "amount_rial, paid_on) VALUES (:id, :u, :d, :a, :t, 100, '2026-10-01')"
            ),
            {
                "id": ids["settlement"],
                "u": user,
                "d": ids["debt"],
                "a": account,
                "t": settlement_tx,
            },
        )
        ids["cheque"] = new_cheque(conn, user, party)
        ids["audit"] = uid()
        conn.execute(
            text(
                "INSERT INTO audit_logs (id, user_id, action, entity_type, source) "
                "VALUES (:id, :u, 'test', 'x', 'system')"
            ),
            {"id": ids["audit"], "u": user},
        )
    return ids


@pytest.mark.parametrize(
    ("table", "key"),
    [
        ("ledger_entries", "entry"),
        ("transactions", "income"),
        ("debts", "debt"),
        ("debt_settlements", "settlement"),
        ("cheques", "cheque"),
        ("audit_logs", "audit"),
    ],
)
def test_t09_rows_can_never_be_deleted(
    clean_engine: Engine, committed: dict[str, str], table: str, key: str
) -> None:
    def scenario(conn: Connection) -> None:
        conn.execute(text(f"DELETE FROM {table} WHERE id = :id"), {"id": committed[key]})  # noqa: S608

    rejected(clean_engine, scenario)


@pytest.mark.parametrize(
    ("sql", "key"),
    [
        ("UPDATE ledger_entries SET amount_rial = 5 WHERE id = :id", "entry"),
        ("UPDATE audit_logs SET action = 'tampered' WHERE id = :id", "audit"),
        ("UPDATE transactions SET amount_rial = 5 WHERE id = :id", "income"),
        ("UPDATE transactions SET occurred_on = '2020-01-01' WHERE id = :id", "income"),
        ("UPDATE transactions SET kind = 'expense' WHERE id = :id", "income"),
        ("UPDATE debts SET original_amount_rial = 5000 WHERE id = :id", "debt"),
        ("UPDATE debts SET direction = 'receivable' WHERE id = :id", "debt"),
        ("UPDATE debt_settlements SET amount_rial = 5 WHERE id = :id", "settlement"),
        ("UPDATE cheques SET amount_rial = 5 WHERE id = :id", "cheque"),
        ("UPDATE cheques SET direction = 'received' WHERE id = :id", "cheque"),
    ],
)
def test_t09_protected_columns_cannot_change(
    clean_engine: Engine, committed: dict[str, str], sql: str, key: str
) -> None:
    def scenario(conn: Connection) -> None:
        conn.execute(text(sql), {"id": committed[key]})

    rejected(clean_engine, scenario)


@pytest.mark.parametrize(
    ("sql", "key"),
    [
        ("UPDATE transactions SET description = 'edited' WHERE id = :id", "income"),
        ("UPDATE debts SET due_date = '2027-01-01', description = 'x' WHERE id = :id", "debt"),
        ("UPDATE cheques SET status = 'bounced' WHERE id = :id", "cheque"),
        ("UPDATE accounts SET is_archived = true WHERE id = :id", "account"),
    ],
)
def test_t09_allowed_columns_can_change(
    clean_engine: Engine, committed: dict[str, str], sql: str, key: str
) -> None:
    def scenario(conn: Connection) -> None:
        conn.execute(text(sql), {"id": committed[key]})

    accepted(clean_engine, scenario)


def test_t09_a_voided_transaction_cannot_be_unvoided_or_redated(
    clean_engine: Engine, committed: dict[str, str]
) -> None:
    with clean_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE transactions SET status='voided', voided_at='2026-10-02T00:00:00Z' "
                "WHERE id = :id"
            ),
            {"id": committed["income"]},
        )
    for sql in (
        "UPDATE transactions SET status='posted', voided_at=NULL WHERE id = :id",
        "UPDATE transactions SET voided_at='2026-11-01T00:00:00Z' WHERE id = :id",
    ):

        def scenario(conn: Connection, sql: str = sql) -> None:
            conn.execute(text(sql), {"id": committed["income"]})

        rejected(clean_engine, scenario)


def test_t09_a_voided_settlement_cannot_be_unvoided(
    clean_engine: Engine, committed: dict[str, str]
) -> None:
    with clean_engine.begin() as conn:
        conn.execute(
            text("UPDATE debt_settlements SET voided_at = now() WHERE id = :id"),
            {"id": committed["settlement"]},
        )
    rejected(
        clean_engine,
        lambda conn: conn.execute(
            text("UPDATE debt_settlements SET voided_at = NULL WHERE id = :id"),
            {"id": committed["settlement"]},
        ),
    )


# ----------------------------------------------------------------- debts and cheques


@pytest.mark.parametrize(
    "extra",
    [
        {"original": 0},
        {"original": MAX_AMOUNT_RIAL + 1},
        {"original": 1000, "settled": 1001, "status": "settled"},
        {"original": 1000, "settled": 0, "status": "settled"},  # status must match amounts
        {"original": 1000, "settled": 400, "status": "open"},
        {"original": 1000, "settled": 1000, "status": "partial"},
        {"original": 1000, "settled": 400, "status": "cancelled"},  # cannot cancel a settled debt
        {"due": "2026-09-30"},  # due before issue date
        {"pnl": True},  # recognized in P&L but no category
        {"origin": "weird"},
    ],
)
def test_debt_checks_reject_inconsistent_rows(
    clean_engine: Engine, extra: dict[str, object]
) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_debt(conn, user, new_party(conn, user), **extra)  # type: ignore[arg-type]

    rejected(clean_engine, scenario)


@pytest.mark.parametrize(
    "extra",
    [
        {"settled": 0, "status": "open"},
        {"settled": 400, "status": "partial"},
        {"settled": 1000, "status": "settled"},
        {"settled": 0, "status": "cancelled"},
        {"due": "2026-10-01"},
    ],
)
def test_debt_checks_accept_consistent_rows(clean_engine: Engine, extra: dict[str, object]) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        new_debt(conn, user, new_party(conn, user), original=1000, **extra)  # type: ignore[arg-type]

    accepted(clean_engine, scenario)


def test_loan_rules(clean_engine: Engine) -> None:
    def pnl_on_loan(conn: Connection) -> None:
        user = new_user(conn)
        category = new_category(conn, user, "income")
        new_debt(conn, user, new_party(conn, user), origin="loan", pnl=True, cat=category)

    def principal_on_non_loan(conn: Connection) -> None:
        user = new_user(conn)
        account = new_account(conn, user)
        tx = post_tx(conn, user, "debt_principal", 1000, account, 1000)
        new_debt(conn, user, new_party(conn, user), origin="other", principal_transaction_id=tx)

    def pnl_with_category(conn: Connection) -> None:
        user = new_user(conn)
        category = new_category(conn, user, "income")
        new_debt(conn, user, new_party(conn, user), origin="credit_sale", pnl=True, cat=category)

    rejected(clean_engine, pnl_on_loan)
    rejected(clean_engine, principal_on_non_loan)
    accepted(clean_engine, pnl_with_category)


@pytest.mark.parametrize(
    "extra",
    [
        {"amount": 0},
        {"debt": "SELF_DEBT", "cat": "SELF_CAT"},  # exactly one purpose
        {"status": "cleared"},  # cleared needs clearing tx, account and date
        {"status": "pending", "cleared_on": "2026-12-16"},
        {"status": "weird"},
        {"num": "  "},
        {"bank": ""},
    ],
)
def test_cheque_checks(clean_engine: Engine, extra: dict[str, object]) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        party = new_party(conn, user)
        params = dict(extra)
        if params.get("debt") == "SELF_DEBT":
            params["debt"] = new_debt(conn, user, party)
            params["cat"] = new_category(conn, user, "expense")
        new_cheque(conn, user, party, **params)

    rejected(clean_engine, scenario)


def test_cheque_number_is_unique_per_user_bank_and_direction(clean_engine: Engine) -> None:
    def duplicate(conn: Connection) -> None:
        user = new_user(conn)
        party = new_party(conn, user)
        new_cheque(conn, user, party, num="123", bank="melli", dir="issued")
        new_cheque(conn, user, party, num="123", bank="melli", dir="issued")

    def variations(conn: Connection) -> None:
        user = new_user(conn)
        other_user = new_user(conn)
        party, other_party = new_party(conn, user), new_party(conn, other_user)
        new_cheque(conn, user, party, num="123", bank="melli", dir="issued")
        new_cheque(conn, user, party, num="123", bank="melli", dir="received")
        new_cheque(conn, user, party, num="123", bank="mellat", dir="issued")
        new_cheque(conn, other_user, other_party, num="123", bank="melli", dir="issued")

    rejected(clean_engine, duplicate)
    accepted(clean_engine, variations)


def test_cleared_cheque_needs_complete_clearing_data(clean_engine: Engine) -> None:
    def scenario(conn: Connection) -> None:
        user = new_user(conn)
        account = new_account(conn, user)
        tx = post_tx(conn, user, "cheque_clearing", 1000, account, -1000)
        new_cheque(
            conn,
            user,
            new_party(conn, user),
            status="cleared",
            clr=tx,
            acc=account,
            cleared_on="2026-12-16",
        )

    accepted(clean_engine, scenario)


# ------------------------------------------------------------------------- uniqueness


def test_names_are_unique_per_user_and_email_is_case_insensitive(clean_engine: Engine) -> None:
    # Email case-insensitivity needs real (or ICU-backed) citext. The pgserver
    # sandbox build has neither, so email comparison is byte-wise there and the
    # cross-case part cannot hold — only that environment gets the exact-duplicate
    # variant; per-user name uniqueness is checked everywhere.
    with clean_engine.connect() as conn:
        case_insensitive = (
            conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'citext'")).scalar()
            is not None
        ) or (
            conn.execute(
                text("SELECT 1 FROM pg_collation WHERE collname = 'citext_ci' AND collprovider = 'i'")
            ).scalar()
            is not None
        )

    def duplicate_account(conn: Connection) -> None:
        user = new_user(conn)
        new_account(conn, user, name="صندوق")
        new_account(conn, user, name="صندوق")

    def same_name_other_user(conn: Connection) -> None:
        new_account(conn, new_user(conn), name="صندوق")
        new_account(conn, new_user(conn), name="صندوق")

    def duplicate_email(conn: Connection) -> None:
        new_user(conn, "Ali@Example.test")
        new_user(conn, "ali@example.TEST")

    def duplicate_email_exact(conn: Connection) -> None:
        new_user(conn, "ali@example.test")
        new_user(conn, "ali@example.test")

    rejected(clean_engine, duplicate_account)
    accepted(clean_engine, same_name_other_user)
    rejected(clean_engine, duplicate_email_exact)  # holds with any citext shape
    if case_insensitive:
        rejected(clean_engine, duplicate_email)


def test_idempotency_key_is_unique_per_user_and_endpoint(clean_engine: Engine) -> None:
    insert = text(
        "INSERT INTO idempotency_keys (user_id, key, endpoint, request_hash, response_status, "
        "response_body, expires_at) VALUES (:u, :k, :e, 'h', 201, '{}', now() + interval '1 day')"
    )

    def duplicate(conn: Connection) -> None:
        user = new_user(conn)
        conn.execute(insert, {"u": user, "k": "key-12345678", "e": "a"})
        conn.execute(insert, {"u": user, "k": "key-12345678", "e": "a"})

    def short_key(conn: Connection) -> None:
        conn.execute(insert, {"u": new_user(conn), "k": "short", "e": "a"})

    rejected(clean_engine, duplicate)
    rejected(clean_engine, short_key)
