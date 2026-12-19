"""Seed a demo tenant for the phase-4 frontend (docs/08).

Targets a running API at http://localhost:8000 (start it with `make api`). Creates:
  - one demo user (login if already registered)
  - two accounts (cash, bank)
  - one party (a supplier)
  - a few income/expense transactions against the default categories
  - one received cheque due soon, so it shows on the dashboard's upcoming list

Financial writes carry an Idempotency-Key derived from the operation, so
re-running returns the stored result instead of duplicating rows. Accounts and
parties (no Idempotency-Key) are get-or-create by name. Leftover cheques from
previous E2E runs are cancelled first so the dashboard list stays clean.

Run:  python backend/scripts/seed_demo.py
"""

from __future__ import annotations

import sys
import uuid
from datetime import date, timedelta

import httpx2 as httpx

API = "http://localhost:8000/api/v1"
DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "Zebra-4920"
DEMO_BUSINESS = "فروشگاه دمو"
DEMO_NAME = "کاربر دمو"


def key(name: str) -> str:
    """Deterministic Idempotency-Key so re-runs are safe (same key + body → stored result)."""
    return f"seed-{name}-{uuid.uuid5(uuid.NAMESPACE_DNS, 'sfa.demo.seed')}"


def main() -> int:
    client = httpx.Client(base_url=API, timeout=10.0, headers={"Origin": "http://localhost:5173"})

    # --- register or login ---
    reg = client.post(
        "/auth/register",
        json={
            "email": DEMO_EMAIL,
            "password": DEMO_PASSWORD,
            "business_name": DEMO_BUSINESS,
            "full_name": DEMO_NAME,
        },
    )
    if reg.status_code == 409:
        print("demo user exists, logging in…")
    elif reg.status_code != 201:
        print("register failed:", reg.status_code, reg.text, file=sys.stderr)
        return 1

    login = client.post("/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    if login.status_code != 200:
        print("login failed:", login.status_code, login.text, file=sys.stderr)
        return 1
    token = login.json()["data"]["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    print("logged in as", DEMO_EMAIL)

    # Cancel leftover cheques from previous E2E runs so the dashboard's upcoming
    # list starts clean (only the seed cheque below). Cancelled cheques drop out
    # of the pending list the dashboard reads.
    cleanup_e2e_cheques(client)

    # --- accounts (no Idempotency-Key on this endpoint → get-or-create by name) ---
    cash_id = get_or_create_account(client, "صندوق فروشگاه", "cash", 5_000_000)
    bank_id = get_or_create_account(client, "حساب بانک ملت", "bank", 50_000_000)
    print("accounts:", cash_id, bank_id)

    # --- party (same: get-or-create by name) ---
    party_id = get_or_create_party(client, "تأمین‌کنندهٔ پلاستیک", "company", "021-12345678")
    print("party:", party_id)

    # --- categories (defaults are created on register) ---
    cats = client.get("/categories").json()["data"]
    income_cat = next((c["id"] for c in cats if c["kind"] == "income"), None)
    expense_cat = next((c["id"] for c in cats if c["kind"] == "expense"), None)
    if not income_cat or not expense_cat:
        print("default categories missing:", cats, file=sys.stderr)
        return 1
    print("categories: income", income_cat, "expense", expense_cat)

    today = date.today()
    iso = lambda d: d.isoformat()

    # --- transactions ---
    client.post(
        "/transactions",
        json={
            "kind": "income",
            "amount_rial": 12_000_000,
            "occurred_on": iso(today - timedelta(days=20)),
            "account_id": bank_id,
            "category_id": income_cat,
            "description": "فروش ماه گذشته",
        },
        headers={"Idempotency-Key": key("tx-income-1")},
    )
    client.post(
        "/transactions",
        json={
            "kind": "expense",
            "amount_rial": 3_500_000,
            "occurred_on": iso(today - timedelta(days=5)),
            "account_id": cash_id,
            "category_id": expense_cat,
            "party_id": party_id,
            "description": "خرید مواد اولیه",
        },
        headers={"Idempotency-Key": key("tx-expense-1")},
    )
    print("transactions seeded")

    # --- a received cheque due in ~5 days, so it appears in upcoming_cheques ---
    cheque = client.post(
        "/cheques",
        json={
            "direction": "received",
            "amount_rial": 8_000_000,
            "bank_name": "ملت",
            "cheque_number": "100200300",
            "due_date": iso(today + timedelta(days=5)),
            "party_id": party_id,
            "category_id": income_cat,
            "description": "چک فروش",
        },
        headers={"Idempotency-Key": key("cheque-1")},
    )
    if cheque.status_code not in (200, 201):
        print("cheque create failed:", cheque.status_code, cheque.text, file=sys.stderr)
        return 1
    print("cheque seeded:", cheque.json()["data"]["cheque"]["id"])

    dash = client.get("/dashboard").json()["data"]
    print(
        "dashboard OK — balance",
        dash["total_balance_rial"],
        "income",
        dash["month_income_rial"],
        "expense",
        dash["month_expense_rial"],
        "upcoming",
        len(dash["upcoming_cheques"]),
    )
    return 0


def cleanup_e2e_cheques(client: httpx.Client) -> None:
    cheques = client.get("/cheques").json()["data"]
    cancelled = 0
    for c in cheques:
        if c["status"] == "pending" and str(c["cheque_number"]).startswith("E2E-"):
            client.post(f"/cheques/{c['id']}/cancel", headers={"Idempotency-Key": key(f"cancel-{c['id']}")})
            cancelled += 1
    if cancelled:
        print(f"cancelled {cancelled} leftover E2E cheque(s)")


def get_or_create_account(
    client: httpx.Client, name: str, kind: str, opening: int
) -> str:
    existing = next((a for a in client.get("/accounts").json()["data"] if a["name"] == name), None)
    if existing:
        return existing["id"]
    resp = client.post(
        "/accounts",
        json={"name": name, "type": kind, "opening_balance_rial": opening},
        headers={"Idempotency-Key": key(f"account-{name}")},
    )
    return _ok(resp, name)["id"]


def get_or_create_party(
    client: httpx.Client, name: str, kind: str, phone: str
) -> str:
    existing = next((p for p in client.get("/parties").json()["data"] if p["name"] == name), None)
    if existing:
        return existing["id"]
    resp = client.post(
        "/parties",
        json={"name": name, "type": kind, "phone": phone},
        headers={"Idempotency-Key": key(f"party-{name}")},
    )
    return _ok(resp, name)["id"]


def _ok(resp: httpx.Response, name: str) -> dict:
    if resp.status_code in (200, 201):
        return resp.json()["data"]
    print(f"{name} failed: {resp.status_code} {resp.text}", file=sys.stderr)
    raise SystemExit(1)


if __name__ == "__main__":
    raise SystemExit(main())
