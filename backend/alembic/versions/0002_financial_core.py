"""Financial core: tables, CHECK constraints, immutability triggers, ledger balance trigger, RLS.

Revision ID: 0002
Revises: 0001

Design notes (docs/03-data-model.md, docs/adr/0010-tenant-isolation.md):
* every tenant table has UNIQUE (user_id, id) and other tables reference it with a composite
  foreign key (user_id, x_id) -> a row can never point to another user's row;
* ledger rows, audit rows, transactions, debts, settlements and cheques can never be deleted;
  ledger and audit rows can never be updated; other tables only allow specific columns to change;
* a deferred constraint trigger verifies, at COMMIT, that every transaction's ledger entries are
  consistent (transfer sums to zero, reversal mirrors the original, ...);
* Row Level Security (forced) restricts every tenant table to `app.user_id`.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MAX = 10_000_000_000_000  # 10^13 rial
ENUM = sa.String(24)

TENANT_TABLES = (
    "accounts",
    "categories",
    "parties",
    "transactions",
    "ledger_entries",
    "debts",
    "debt_settlements",
    "cheques",
    "audit_logs",
    "idempotency_keys",
)


def pk(table: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}"))


def uq(table: str, *cols: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(*cols, name=op.f(f"uq_{table}_{'_'.join(cols)}"))


def fk(table: str, cols: Sequence[str], ref: str, ref_cols: Sequence[str]) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        list(cols),
        [f"{ref}.{c}" for c in ref_cols],
        name=op.f(f"fk_{table}_{'_'.join(cols)}_{ref}"),
    )


def user_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"), ondelete="RESTRICT"
    )


def ck(table: str, name: str, expr: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(expr, name=op.f(f"ck_{table}_{name}"))


def in_list(column: str, values: Sequence[str]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def id_col() -> sa.Column[Any]:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def user_col() -> sa.Column[Any]:
    return sa.Column("user_id", sa.Uuid(), nullable=False)


def created_col() -> sa.Column[Any]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def amount_col(name: str = "amount_rial") -> sa.Column[Any]:
    return sa.Column(name, sa.BigInteger(), nullable=False)


def upgrade() -> None:
    # ------------------------------------------------------------------ tables
    op.create_table(
        "users",
        id_col(),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.Text()),
        sa.Column("business_name", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        created_col(),
        pk("users"),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
        ck("users", "email_not_blank", "length(btrim(email::text)) > 0"),
    )

    op.create_table(
        "accounts",
        id_col(),
        user_col(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("type", ENUM, nullable=False),
        sa.Column("opening_balance_rial", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        created_col(),
        pk("accounts"),
        user_fk("accounts"),
        uq("accounts", "user_id", "id"),
        uq("accounts", "user_id", "name"),
        ck("accounts", "name_not_blank", "length(btrim(name)) > 0"),
        ck("accounts", "type_valid", in_list("type", ["cash", "bank", "pos", "other"])),
        ck("accounts", "opening_balance_range", f"opening_balance_rial BETWEEN 0 AND {MAX}"),
    )

    op.create_table(
        "categories",
        id_col(),
        user_col(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", ENUM, nullable=False),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        created_col(),
        pk("categories"),
        user_fk("categories"),
        uq("categories", "user_id", "id"),
        uq("categories", "user_id", "kind", "name"),
        ck("categories", "name_not_blank", "length(btrim(name)) > 0"),
        ck("categories", "kind_valid", in_list("kind", ["income", "expense"])),
    )

    op.create_table(
        "parties",
        id_col(),
        user_col(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("type", ENUM, nullable=False),
        sa.Column("phone", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        created_col(),
        pk("parties"),
        user_fk("parties"),
        uq("parties", "user_id", "id"),
        uq("parties", "user_id", "name"),
        ck("parties", "name_not_blank", "length(btrim(name)) > 0"),
        ck("parties", "type_valid", in_list("type", ["person", "company"])),
    )

    op.create_table(
        "transactions",
        id_col(),
        user_col(),
        sa.Column("kind", ENUM, nullable=False),
        amount_col(),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("party_id", sa.Uuid()),
        sa.Column("status", ENUM, nullable=False),
        sa.Column("reverses_transaction_id", sa.Uuid()),
        sa.Column("source", ENUM, nullable=False),
        created_col(),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        sa.Column("void_reason", sa.Text()),
        pk("transactions"),
        user_fk("transactions"),
        uq("transactions", "user_id", "id"),
        uq("transactions", "reverses_transaction_id"),
        fk("transactions", ["user_id", "category_id"], "categories", ["user_id", "id"]),
        fk("transactions", ["user_id", "party_id"], "parties", ["user_id", "id"]),
        fk("transactions", ["user_id", "reverses_transaction_id"], "transactions", ["user_id", "id"]),
        ck(
            "transactions",
            "kind_valid",
            in_list(
                "kind",
                ["income", "expense", "transfer", "debt_principal", "debt_settlement",
                 "cheque_clearing", "reversal"],
            ),
        ),
        ck("transactions", "status_valid", in_list("status", ["posted", "voided"])),
        ck("transactions", "source_valid", in_list("source", ["ui", "assistant", "system"])),
        ck("transactions", "amount_range", f"amount_rial BETWEEN 1 AND {MAX}"),
        ck("transactions", "category_rule", "(kind IN ('income', 'expense')) = (category_id IS NOT NULL)"),
        ck("transactions", "reversal_link", "(kind = 'reversal') = (reverses_transaction_id IS NOT NULL)"),
        ck("transactions", "void_consistency", "(status = 'voided') = (voided_at IS NOT NULL)"),
        ck("transactions", "reversal_not_voidable", "kind <> 'reversal' OR status = 'posted'"),
    )
    op.create_index("ix_transactions_user_id_occurred_on", "transactions", ["user_id", "occurred_on"])
    op.create_index(
        "ix_transactions_user_id_kind_occurred_on", "transactions", ["user_id", "kind", "occurred_on"]
    )

    op.create_table(
        "ledger_entries",
        id_col(),
        user_col(),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        amount_col(),
        created_col(),
        pk("ledger_entries"),
        user_fk("ledger_entries"),
        fk("ledger_entries", ["user_id", "transaction_id"], "transactions", ["user_id", "id"]),
        fk("ledger_entries", ["user_id", "account_id"], "accounts", ["user_id", "id"]),
        ck(
            "ledger_entries",
            "amount_nonzero_in_range",
            f"amount_rial <> 0 AND amount_rial BETWEEN -{MAX} AND {MAX}",
        ),
    )
    op.create_index("ix_ledger_entries_user_id_account_id", "ledger_entries", ["user_id", "account_id"])
    op.create_index("ix_ledger_entries_transaction_id", "ledger_entries", ["transaction_id"])

    op.create_table(
        "debts",
        id_col(),
        user_col(),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("direction", ENUM, nullable=False),
        amount_col("original_amount_rial"),
        sa.Column("settled_amount_rial", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("issued_on", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("origin", ENUM, nullable=False),
        sa.Column("recognize_in_pnl", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("description", sa.Text()),
        sa.Column("principal_transaction_id", sa.Uuid()),
        sa.Column("status", ENUM, nullable=False),
        created_col(),
        pk("debts"),
        user_fk("debts"),
        uq("debts", "user_id", "id"),
        uq("debts", "principal_transaction_id"),
        fk("debts", ["user_id", "party_id"], "parties", ["user_id", "id"]),
        fk("debts", ["user_id", "category_id"], "categories", ["user_id", "id"]),
        fk("debts", ["user_id", "principal_transaction_id"], "transactions", ["user_id", "id"]),
        ck("debts", "direction_valid", in_list("direction", ["payable", "receivable"])),
        ck("debts", "origin_valid", in_list("origin", ["loan", "credit_purchase", "credit_sale", "other"])),
        ck("debts", "status_valid", in_list("status", ["open", "partial", "settled", "cancelled"])),
        ck("debts", "original_range", f"original_amount_rial BETWEEN 1 AND {MAX}"),
        ck("debts", "settled_range", "settled_amount_rial BETWEEN 0 AND original_amount_rial"),
        ck("debts", "due_after_issue", "due_date IS NULL OR due_date >= issued_on"),
        ck("debts", "pnl_needs_category", "NOT recognize_in_pnl OR category_id IS NOT NULL"),
        ck("debts", "pnl_not_for_loans", "NOT recognize_in_pnl OR origin <> 'loan'"),
        ck("debts", "principal_only_loans", "principal_transaction_id IS NULL OR origin = 'loan'"),
        ck(
            "debts",
            "status_matches_amounts",
            "status = 'cancelled' OR status = CASE WHEN settled_amount_rial = 0 THEN 'open' "
            "WHEN settled_amount_rial = original_amount_rial THEN 'settled' ELSE 'partial' END",
        ),
        ck("debts", "cancelled_unsettled", "status <> 'cancelled' OR settled_amount_rial = 0"),
    )
    op.create_index("ix_debts_user_id_status_due_date", "debts", ["user_id", "status", "due_date"])

    op.create_table(
        "debt_settlements",
        id_col(),
        user_col(),
        sa.Column("debt_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        amount_col(),
        sa.Column("paid_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("voided_at", sa.DateTime(timezone=True)),
        created_col(),
        pk("debt_settlements"),
        user_fk("debt_settlements"),
        uq("debt_settlements", "transaction_id"),
        fk("debt_settlements", ["user_id", "debt_id"], "debts", ["user_id", "id"]),
        fk("debt_settlements", ["user_id", "account_id"], "accounts", ["user_id", "id"]),
        fk("debt_settlements", ["user_id", "transaction_id"], "transactions", ["user_id", "id"]),
        ck("debt_settlements", "amount_range", f"amount_rial BETWEEN 1 AND {MAX}"),
    )
    op.create_index("ix_debt_settlements_debt_id", "debt_settlements", ["debt_id"])

    op.create_table(
        "cheques",
        id_col(),
        user_col(),
        sa.Column("party_id", sa.Uuid(), nullable=False),
        sa.Column("direction", ENUM, nullable=False),
        sa.Column("cheque_number", sa.Text(), nullable=False),
        sa.Column("bank_name", sa.Text(), nullable=False),
        amount_col(),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", ENUM, nullable=False),
        sa.Column("debt_id", sa.Uuid()),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("account_id", sa.Uuid()),
        sa.Column("clearing_transaction_id", sa.Uuid()),
        sa.Column("cleared_on", sa.Date()),
        sa.Column("description", sa.Text()),
        created_col(),
        pk("cheques"),
        user_fk("cheques"),
        uq("cheques", "user_id", "id"),
        uq("cheques", "user_id", "direction", "bank_name", "cheque_number"),
        uq("cheques", "clearing_transaction_id"),
        fk("cheques", ["user_id", "party_id"], "parties", ["user_id", "id"]),
        fk("cheques", ["user_id", "debt_id"], "debts", ["user_id", "id"]),
        fk("cheques", ["user_id", "category_id"], "categories", ["user_id", "id"]),
        fk("cheques", ["user_id", "account_id"], "accounts", ["user_id", "id"]),
        fk("cheques", ["user_id", "clearing_transaction_id"], "transactions", ["user_id", "id"]),
        ck("cheques", "direction_valid", in_list("direction", ["received", "issued"])),
        ck("cheques", "status_valid", in_list("status", ["pending", "cleared", "bounced", "cancelled"])),
        ck("cheques", "amount_range", f"amount_rial BETWEEN 1 AND {MAX}"),
        ck("cheques", "number_not_blank", "length(btrim(cheque_number)) > 0"),
        ck("cheques", "bank_not_blank", "length(btrim(bank_name)) > 0"),
        ck("cheques", "purpose_exclusive", "NOT (debt_id IS NOT NULL AND category_id IS NOT NULL)"),
        ck(
            "cheques",
            "cleared_complete",
            "status <> 'cleared' OR (clearing_transaction_id IS NOT NULL "
            "AND account_id IS NOT NULL AND cleared_on IS NOT NULL)",
        ),
        ck(
            "cheques",
            "clearing_only_when_cleared",
            "status = 'cleared' OR (clearing_transaction_id IS NULL AND cleared_on IS NULL)",
        ),
    )
    op.create_index("ix_cheques_user_id_status_due_date", "cheques", ["user_id", "status", "due_date"])

    op.create_table(
        "audit_logs",
        id_col(),
        user_col(),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("entity_type", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.Uuid()),
        sa.Column("before", postgresql.JSONB()),
        sa.Column("after", postgresql.JSONB()),
        sa.Column("request_id", sa.Text()),
        sa.Column("source", ENUM, nullable=False),
        created_col(),
        pk("audit_logs"),
        user_fk("audit_logs"),
        ck("audit_logs", "source_valid", in_list("source", ["ui", "assistant", "system"])),
    )
    op.create_index(
        "ix_audit_logs_user_id_entity_type_entity_id",
        "audit_logs",
        ["user_id", "entity_type", "entity_id"],
    )
    op.create_index("ix_audit_logs_user_id_created_at", "audit_logs", ["user_id", "created_at"])

    op.create_table(
        "idempotency_keys",
        id_col(),
        user_col(),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=False),
        sa.Column("response_body", postgresql.JSONB(), nullable=False),
        created_col(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        pk("idempotency_keys"),
        user_fk("idempotency_keys"),
        uq("idempotency_keys", "user_id", "endpoint", "key"),
        ck("idempotency_keys", "key_length", "length(key) BETWEEN 8 AND 128"),
    )
    op.create_index("ix_idempotency_keys_expires_at", "idempotency_keys", ["expires_at"])

    # --------------------------------------------------------- immutability triggers
    op.execute(
        """
        CREATE FUNCTION forbid_delete() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Deleting rows from % is not allowed', TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION forbid_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Updating rows of % is not allowed', TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION forbid_column_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE col text;
        BEGIN
            FOREACH col IN ARRAY TG_ARGV LOOP
                IF to_jsonb(OLD) -> col IS DISTINCT FROM to_jsonb(NEW) -> col THEN
                    RAISE EXCEPTION 'Column %.% is immutable', TG_TABLE_NAME, col
                        USING ERRCODE = 'integrity_constraint_violation';
                END IF;
            END LOOP;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION forbid_unvoid() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.voided_at IS NOT NULL AND NEW.voided_at IS DISTINCT FROM OLD.voided_at THEN
                RAISE EXCEPTION 'A voided row of % cannot be changed back', TG_TABLE_NAME
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END $$
        """
    )
    for table in ("transactions", "ledger_entries", "debts", "debt_settlements", "cheques", "audit_logs"):
        op.execute(
            f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_delete()"
        )
    for table in ("ledger_entries", "audit_logs"):
        op.execute(
            f"CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_update()"
        )
    immutable = {
        "transactions": ["user_id", "kind", "amount_rial", "occurred_on",
                         "reverses_transaction_id", "source", "created_at"],
        "debts": ["user_id", "party_id", "direction", "original_amount_rial", "issued_on",
                  "origin", "principal_transaction_id", "created_at"],
        "debt_settlements": ["user_id", "debt_id", "account_id", "transaction_id", "amount_rial",
                             "paid_on", "note", "created_at"],
        "cheques": ["user_id", "direction", "amount_rial", "created_at"],
    }
    for table, columns in immutable.items():
        args = ", ".join(f"'{c}'" for c in columns)
        op.execute(
            f"CREATE TRIGGER {table}_immutable_columns BEFORE UPDATE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION forbid_column_change({args})"
        )
    for table in ("transactions", "debt_settlements"):
        op.execute(
            f"CREATE TRIGGER {table}_no_unvoid BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION forbid_unvoid()"
        )

    # ------------------------------------------------- ledger consistency (at COMMIT)
    op.execute(
        """
        CREATE FUNCTION check_transaction_ledger() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            tx_id uuid; tx transactions%ROWTYPE;
            n int; total bigint; max_amount bigint; min_amount bigint;
            orig_n int; orig_total bigint;
        BEGIN
            IF TG_TABLE_NAME = 'transactions' THEN tx_id := NEW.id; ELSE tx_id := NEW.transaction_id; END IF;
            SELECT * INTO tx FROM transactions WHERE id = tx_id;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT count(*), coalesce(sum(amount_rial), 0), max(amount_rial), min(amount_rial)
              INTO n, total, max_amount, min_amount
              FROM ledger_entries WHERE transaction_id = tx_id;
            IF n = 0 THEN
                RAISE EXCEPTION 'Transaction % has no ledger entries', tx_id
                    USING ERRCODE = 'check_violation';
            END IF;
            IF tx.kind = 'transfer' THEN
                IF n <> 2 OR total <> 0 OR max_amount <> tx.amount_rial OR min_amount <> -tx.amount_rial THEN
                    RAISE EXCEPTION 'Transfer % must have two opposite entries of its amount', tx_id
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSIF tx.kind = 'reversal' THEN
                SELECT count(*), coalesce(sum(amount_rial), 0) INTO orig_n, orig_total
                  FROM ledger_entries WHERE transaction_id = tx.reverses_transaction_id;
                IF n <> orig_n OR total <> -orig_total OR EXISTS (
                    SELECT 1 FROM ledger_entries o
                     WHERE o.transaction_id = tx.reverses_transaction_id
                       AND NOT EXISTS (
                           SELECT 1 FROM ledger_entries r
                            WHERE r.transaction_id = tx_id AND r.account_id = o.account_id
                              AND r.amount_rial = -o.amount_rial)
                ) THEN
                    RAISE EXCEPTION 'Reversal % must mirror the entries of the original', tx_id
                        USING ERRCODE = 'check_violation';
                END IF;
            ELSE
                IF n <> 1 OR abs(total) <> tx.amount_rial THEN
                    RAISE EXCEPTION 'Transaction % must have exactly one entry of its amount', tx_id
                        USING ERRCODE = 'check_violation';
                END IF;
                IF (tx.kind = 'income' AND total < 0) OR (tx.kind = 'expense' AND total > 0) THEN
                    RAISE EXCEPTION 'Transaction % has the wrong sign for its kind', tx_id
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NULL;
        END $$
        """
    )
    for table in ("transactions", "ledger_entries"):
        op.execute(
            f"CREATE CONSTRAINT TRIGGER {table}_ledger_check AFTER INSERT ON {table} "
            "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION check_transaction_ledger()"
        )

    # --------------------------------------------------------------- row level security
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            "USING (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid) "
            "WITH CHECK (user_id = NULLIF(current_setting('app.user_id', true), '')::uuid)"
        )


def downgrade() -> None:
    for table in (
        "idempotency_keys", "audit_logs", "cheques", "debt_settlements", "debts",
        "ledger_entries", "transactions", "parties", "categories", "accounts", "users",
    ):
        op.drop_table(table)
    for function in (
        "check_transaction_ledger", "forbid_unvoid", "forbid_column_change",
        "forbid_update", "forbid_delete",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {function}()")
