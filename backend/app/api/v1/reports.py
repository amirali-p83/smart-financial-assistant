from datetime import date

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import report_service
from app.api.schemas import MAX_REPORT_DAYS, ApiResponse, respond
from app.domain.enums import DebtDirection
from app.domain.errors import RuleViolation
from app.services.reports import ReportService
from app.services.schemas import (
    CashFlowReport,
    DashboardView,
    DueTodayReport,
    IncomeExpensePoint,
    MonthlySummary,
    ProfitLossReport,
    UpcomingReport,
)

router = APIRouter(tags=["reports"])


def checked_range(start: date, end: date) -> tuple[date, date]:
    if end < start or (end - start).days > MAX_REPORT_DAYS:
        raise RuleViolation(
            "بازه تاریخ معتبر نیست (شروع باید قبل از پایان و حداکثر ۵ سال باشد).",
            code="VALIDATION_ERROR",
            details=[{"field": "from", "issue": "invalid_range"}],
        )
    return start, end


@router.get("/dashboard", response_model=ApiResponse[DashboardView])
def get_dashboard(
    request: Request, service: ReportService = Depends(report_service)
) -> ApiResponse[DashboardView]:
    return respond(request, service.dashboard())


@router.get("/due-today", response_model=ApiResponse[DueTodayReport])
def due_today(
    request: Request, service: ReportService = Depends(report_service)
) -> ApiResponse[DueTodayReport]:
    """Items whose due date has arrived (≤ today): pending issued cheques and
    open payables. The frontend asks the user on app open whether each was
    paid, then clears/bounces the cheque or settles the debt accordingly."""
    return respond(request, service.due_today())


@router.get("/reports/monthly", response_model=ApiResponse[MonthlySummary])
def monthly_report(
    request: Request,
    jalali_year: int = Query(..., ge=1300, le=1600),
    jalali_month: int = Query(..., ge=1, le=12),
    service: ReportService = Depends(report_service),
) -> ApiResponse[MonthlySummary]:
    return respond(request, service.monthly_summary(jalali_year, jalali_month))


@router.get("/reports/income-expense-series", response_model=ApiResponse[list[IncomeExpensePoint]])
def income_expense_series(
    request: Request,
    months: int = Query(6, ge=1, le=24),
    service: ReportService = Depends(report_service),
) -> ApiResponse[list[IncomeExpensePoint]]:
    return respond(request, service.income_expense_series(months))


@router.get("/reports/cash-flow", response_model=ApiResponse[CashFlowReport])
def cash_flow_report(
    request: Request,
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
    service: ReportService = Depends(report_service),
) -> ApiResponse[CashFlowReport]:
    return respond(request, service.cash_flow(*checked_range(date_from, date_to)))


@router.get("/reports/profit-loss", response_model=ApiResponse[ProfitLossReport])
def profit_loss_report(
    request: Request,
    date_from: date = Query(..., alias="from"),
    date_to: date = Query(..., alias="to"),
    service: ReportService = Depends(report_service),
) -> ApiResponse[ProfitLossReport]:
    return respond(request, service.profit_and_loss(*checked_range(date_from, date_to)))


@router.get("/reports/obligations", response_model=ApiResponse[UpcomingReport])
def obligations_report(
    request: Request,
    until: date | None = None,
    direction: DebtDirection = DebtDirection.PAYABLE,
    service: ReportService = Depends(report_service),
) -> ApiResponse[UpcomingReport]:
    """Future obligations (`payable`) or expected inflows (`receivable`) up to `until`
    (default: the end of the current Jalali month)."""
    cutoff = until or service.end_of_current_month()
    return respond(request, service.upcoming(direction, cutoff))
