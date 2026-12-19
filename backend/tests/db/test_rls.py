"""Row Level Security (ADR-0010) — second line of defence behind the application filters.

The test connection is a superuser (like the docker/CI database user) and therefore bypasses RLS.
To prove the policies work, these tests switch to an unprivileged role inside a transaction.
In production the application connects as such a role (phase 7).
"""

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from app.db.base import Base
from tests.db.helpers import new_account, new_category, new_party, new_user, post_tx

pytestmark = pytest.mark.integration

ROLE = "sfa_rls_probe"


@pytest.fixture
def probe_role(clean_engine: Engine) -> str:
    with clean_engine.begin() as conn:
        conn.execute(
            text(
                f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') "
                f"THEN CREATE ROLE {ROLE} NOLOGIN; END IF; END $$"
            )
        )
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"GRANT SELECT, INSERT, UPDATE ON {tables} TO {ROLE}"))
    return ROLE


def as_probe(conn: Connection, role: str, user_id: str | None) -> None:
    conn.execute(text(f"SET LOCAL ROLE {role}"))
    if user_id is not None:
        conn.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": user_id})


def test_each_user_sees_only_their_own_rows(clean_engine: Engine, probe_role: str) -> None:
    with clean_engine.begin() as conn:
        a, b = new_user(conn), new_user(conn)
        new_account(conn, a, "a-account")
        new_account(conn, b, "b-account")
        new_category(conn, a)
        new_category(conn, b)
        new_party(conn, b)

    for user, expected in ((a, ["a-account"]), (b, ["b-account"])):
        with clean_engine.begin() as conn:
            as_probe(conn, probe_role, user)
            assert conn.execute(text("SELECT name FROM accounts")).scalars().all() == expected
            assert conn.execute(text("SELECT count(*) FROM categories")).scalar_one() == 1


def test_without_a_user_context_nothing_is_visible(clean_engine: Engine, probe_role: str) -> None:
    with clean_engine.begin() as conn:
        user = new_user(conn)
        new_account(conn, user)
    with clean_engine.begin() as conn:
        as_probe(conn, probe_role, None)
        assert conn.execute(text("SELECT count(*) FROM accounts")).scalar_one() == 0


def test_cannot_write_rows_for_another_user(clean_engine: Engine, probe_role: str) -> None:
    with clean_engine.begin() as conn:
        a, b = new_user(conn), new_user(conn)

    def write_for_other_user(conn: Connection) -> None:
        as_probe(conn, probe_role, a)
        conn.execute(
            text("INSERT INTO accounts (user_id, name, type) VALUES (:u, 'x', 'cash')"), {"u": b}
        )

    with pytest.raises(DBAPIError, match="row-level security"), clean_engine.begin() as conn:
        write_for_other_user(conn)


def test_cannot_update_or_move_another_users_rows(clean_engine: Engine, probe_role: str) -> None:
    with clean_engine.begin() as conn:
        a, b = new_user(conn), new_user(conn)
        b_account = new_account(conn, b, "b-account")
        new_account(conn, a, "a-account")

    with clean_engine.begin() as conn:
        as_probe(conn, probe_role, a)
        updated = conn.execute(
            text("UPDATE accounts SET name = 'hacked' WHERE id = :id"), {"id": b_account}
        )
        assert updated.rowcount == 0  # the row is invisible to user a

    def move_row_to_other_user(conn: Connection) -> None:
        as_probe(conn, probe_role, a)
        conn.execute(text("UPDATE accounts SET user_id = :b WHERE name = 'a-account'"), {"b": b})

    with pytest.raises(DBAPIError, match="row-level security"), clean_engine.begin() as conn:
        move_row_to_other_user(conn)

    with clean_engine.begin() as conn:
        assert (
            conn.execute(
                text("SELECT name FROM accounts WHERE id = :id"), {"id": b_account}
            ).scalar_one()
            == "b-account"
        )


def test_transactions_table_is_protected_too(clean_engine: Engine, probe_role: str) -> None:
    with clean_engine.begin() as conn:
        a, b = new_user(conn), new_user(conn)
        post_tx(conn, b, "income", 100, new_account(conn, b), 100)
    with clean_engine.begin() as conn:
        as_probe(conn, probe_role, a)
        assert conn.execute(text("SELECT count(*) FROM transactions")).scalar_one() == 0
