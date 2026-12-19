"""Raw-SQL helpers for testing database constraints directly (bypassing the services)."""

import uuid
from typing import Any

from sqlalchemy import Connection, text

TODAY = "2026-10-01"


def uid() -> str:
    return str(uuid.uuid4())


def new_user(conn: Connection, email: str | None = None) -> str:
    user_id = uid()
    conn.execute(
        text("INSERT INTO users (id, email, password_hash) VALUES (:id, :email, 'x')"),
        {"id": user_id, "email": email or f"{user_id}@example.test"},
    )
    return user_id


def new_account(conn: Connection, user: str, name: str | None = None, opening: int = 0) -> str:
    account_id = uid()
    conn.execute(
        text(
            "INSERT INTO accounts (id, user_id, name, type, opening_balance_rial) "
            "VALUES (:id, :u, :n, 'cash', :o)"
        ),
        {"id": account_id, "u": user, "n": name or f"acc-{account_id[:8]}", "o": opening},
    )
    return account_id


def new_category(conn: Connection, user: str, kind: str = "income") -> str:
    category_id = uid()
    conn.execute(
        text("INSERT INTO categories (id, user_id, name, kind) VALUES (:id, :u, :n, :k)"),
        {"id": category_id, "u": user, "n": f"cat-{category_id[:8]}", "k": kind},
    )
    return category_id


def new_party(conn: Connection, user: str) -> str:
    party_id = uid()
    conn.execute(
        text("INSERT INTO parties (id, user_id, name, type) VALUES (:id, :u, :n, 'company')"),
        {"id": party_id, "u": user, "n": f"party-{party_id[:8]}"},
    )
    return party_id


def new_tx(
    conn: Connection,
    user: str,
    kind: str,
    amount: int,
    *,
    category: str | None = None,
    reverses: str | None = None,
    status: str = "posted",
    voided_at: str | None = None,
    auto_category: bool = True,
    **extra: Any,
) -> str:
    tx_id = uid()
    if auto_category and kind in ("income", "expense") and category is None:
        category = new_category(conn, user, kind)
    conn.execute(
        text(
            "INSERT INTO transactions (id, user_id, kind, amount_rial, occurred_on, category_id, "
            "reverses_transaction_id, status, voided_at, source) "
            "VALUES (:id, :u, :k, :a, :d, :c, :r, :s, :v, 'ui')"
        ),
        {
            "id": tx_id,
            "u": user,
            "k": kind,
            "a": amount,
            "d": TODAY,
            "c": category,
            "r": reverses,
            "s": status,
            "v": voided_at,
            **extra,
        },
    )
    return tx_id


def new_entry(conn: Connection, user: str, tx: str, account: str, amount: int) -> str:
    entry_id = uid()
    conn.execute(
        text(
            "INSERT INTO ledger_entries (id, user_id, transaction_id, account_id, amount_rial) "
            "VALUES (:id, :u, :t, :a, :m)"
        ),
        {"id": entry_id, "u": user, "t": tx, "a": account, "m": amount},
    )
    return entry_id


def new_debt(
    conn: Connection,
    user: str,
    party: str,
    *,
    original: int = 1000,
    settled: int = 0,
    status: str = "open",
    direction: str = "payable",
    origin: str = "other",
    **extra: Any,
) -> str:
    debt_id = uid()
    params: dict[str, Any] = {
        "id": debt_id,
        "u": user,
        "p": party,
        "dir": direction,
        "o": original,
        "s": settled,
        "st": status,
        "origin": origin,
        "issued": TODAY,
        "due": None,
        "pnl": False,
        "cat": None,
        "ptx": None,
    }
    params.update({("ptx" if k == "principal_transaction_id" else k): v for k, v in extra.items()})
    conn.execute(
        text(
            "INSERT INTO debts (id, user_id, party_id, direction, original_amount_rial, "
            "settled_amount_rial, issued_on, due_date, origin, recognize_in_pnl, category_id, status, principal_transaction_id) "
            "VALUES (:id, :u, :p, :dir, :o, :s, :issued, :due, :origin, :pnl, :cat, :st, :ptx)"
        ),
        params,
    )
    return debt_id


def new_cheque(conn: Connection, user: str, party: str, **extra: Any) -> str:
    cheque_id = uid()
    params: dict[str, Any] = {
        "id": cheque_id,
        "u": user,
        "p": party,
        "dir": "issued",
        "num": f"n-{cheque_id[:8]}",
        "bank": "melli",
        "amount": 1000,
        "due": "2026-12-16",
        "status": "pending",
        "debt": None,
        "cat": None,
        "acc": None,
        "clr": None,
        "cleared_on": None,
    }
    params.update(extra)
    conn.execute(
        text(
            "INSERT INTO cheques (id, user_id, party_id, direction, cheque_number, bank_name, "
            "amount_rial, due_date, status, debt_id, category_id, account_id, "
            "clearing_transaction_id, cleared_on) "
            "VALUES (:id, :u, :p, :dir, :num, :bank, :amount, :due, :status, :debt, :cat, :acc, "
            ":clr, :cleared_on)"
        ),
        params,
    )
    return cheque_id


def post_tx(conn: Connection, user: str, kind: str, amount: int, account: str, signed: int) -> str:
    """A transaction with its single ledger entry (income: +amount, expense: -amount, ...)."""
    tx = new_tx(conn, user, kind, amount)
    new_entry(conn, user, tx, account, signed)
    return tx


def post_transfer(conn: Connection, user: str, src: str, dst: str, amount: int) -> str:
    tx = new_tx(conn, user, "transfer", amount)
    new_entry(conn, user, tx, src, -amount)
    new_entry(conn, user, tx, dst, amount)
    return tx
