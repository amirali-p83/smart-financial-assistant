from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    assistant,
    auth,
    categories,
    cheques,
    debts,
    health,
    me,
    parties,
    reminders,
    reports,
    transactions,
)

api_router = APIRouter(prefix="/api/v1")
for module in (
    health,
    auth,
    me,
    accounts,
    categories,
    parties,
    debts,
    cheques,
    reports,
    assistant,
    reminders,
):
    api_router.include_router(module.router)
api_router.include_router(transactions.router)
api_router.include_router(transactions.transfers_router)
