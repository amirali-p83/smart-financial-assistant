"""Read-only, source-of-truth calculations (never estimated by a language model).

R-14 upcoming obligations · R-15 profit & loss · R-16 percent change · R-17 month boundaries.
"""

import uuid
from collections import defaultdict
from datetime import date
from typing import cast

from sqlalchemy import case, func, select

from app.domain.enums import (
    CategoryKind,
    ChequeDirection,
    ChequeStatus,
    DebtDirection,
    DebtStatus,
    TransactionKind,
    TransactionStatus,
)
from app.domain.jalali import (
    format_jalali,
    gregorian_to_jalali,
    jalali_month_range,
    previous_jalali_month,
)
from app.domain.money import percent_change
from app.models import Account, Category, Cheque, Debt, LedgerEntry, Transaction
from app.services.base import ServiceBase
from app.services.cheques import cheque_view
from app.services.debts import debt_view
from app.services.ledger import LedgerService
from app.services.reference import balances_by_account
from app.services.schemas import (
    CashFlowReport,
    CategoryTotal,
    DashboardView,
    DueTodayItem,
    DueTodayReport,
    IncomeExpensePoint,
    MonthlySummary,
    ProfitLossReport,
    UpcomingChequeView,
    UpcomingItem,
    UpcomingReport,
)

CHEQUE_DIRECTION_FOR = {
    DebtDirection.PAYABLE: ChequeDirection.ISSUED,
    DebtDirection.RECEIVABLE: ChequeDirection.RECEIVED,
}


class ReportService(ServiceBase):
    # ------------------------------------------------------------- balances
    def total_balance(self) -> int:
        """Sum of the balances of all non-archived accounts."""
        with self.read():
            return self._total_balance()

    def _total_balance(self) -> int:
        opening = self.session.execute(
            select(Account.id, Account.opening_balance_rial).where(
                Account.user_id == self.user_id, Account.is_archived.is_(False)
            )
        ).all()
        moved = balances_by_account(self.session, self.user_id)
        return sum(int(start) + moved.get(account_id, 0) for account_id, start in opening)

    # ---------------------------------------------------------- profit & loss
    def profit_and_loss(self, start: date, end: date) -> ProfitLossReport:
        with self.read():
            return self._profit_and_loss(start, end)

    def _profit_and_loss(self, start: date, end: date) -> ProfitLossReport:
        totals: dict[CategoryKind, dict[uuid.UUID, int]] = {
            CategoryKind.INCOME: defaultdict(int),
            CategoryKind.EXPENSE: defaultdict(int),
        }
        # (1) explicitly recorded income/expense (cheques paid straight to a category land here too)
        rows = self.session.execute(
            select(Transaction.kind, Transaction.category_id, func.sum(Transaction.amount_rial))
            .where(
                Transaction.user_id == self.user_id,
                Transaction.status == TransactionStatus.POSTED,
                Transaction.kind.in_([TransactionKind.INCOME, TransactionKind.EXPENSE]),
                Transaction.occurred_on.between(start, end),
            )
            .group_by(Transaction.kind, Transaction.category_id)
        ).all()
        for kind, category_id, total in rows:
            side = CategoryKind.INCOME if kind == TransactionKind.INCOME else CategoryKind.EXPENSE
            # DB CHECK constraints guarantee a category for income/expense and recognised debts.
            totals[side][cast(uuid.UUID, category_id)] += int(total)
        # (2) debts the user chose to recognise (credit sale/purchase), at their issue date
        debts = self.session.execute(
            select(Debt.direction, Debt.category_id, func.sum(Debt.original_amount_rial))
            .where(
                Debt.user_id == self.user_id,
                Debt.recognize_in_pnl.is_(True),
                Debt.status != DebtStatus.CANCELLED,
                Debt.issued_on.between(start, end),
            )
            .group_by(Debt.direction, Debt.category_id)
        ).all()
        for direction, category_id, total in debts:
            side = (
                CategoryKind.INCOME
                if direction == DebtDirection.RECEIVABLE
                else CategoryKind.EXPENSE
            )
            # DB CHECK constraints guarantee a category for income/expense and recognised debts.
            totals[side][cast(uuid.UUID, category_id)] += int(total)

        names = dict(
            self.session.execute(
                select(Category.id, Category.name).where(Category.user_id == self.user_id)
            ).all()
        )

        def breakdown(side: CategoryKind) -> list[CategoryTotal]:
            items = [
                CategoryTotal(category_id=cid, category_name=names.get(cid, ""), amount_rial=amount)
                for cid, amount in totals[side].items()
            ]
            return sorted(items, key=lambda item: (-item.amount_rial, item.category_name))

        income = sum(totals[CategoryKind.INCOME].values())
        expense = sum(totals[CategoryKind.EXPENSE].values())
        return ProfitLossReport(
            start=start,
            end=end,
            income_rial=income,
            expense_rial=expense,
            profit_rial=income - expense,
            income_by_category=breakdown(CategoryKind.INCOME),
            expense_by_category=breakdown(CategoryKind.EXPENSE),
        )

    # -------------------------------------------------------------- cash flow
    def cash_flow(self, start: date, end: date) -> CashFlowReport:
        with self.read():
            return self._cash_flow(start, end)

    def _cash_flow(self, start: date, end: date) -> CashFlowReport:
        inflow, outflow = self.session.execute(
            select(
                func.coalesce(
                    func.sum(case((LedgerEntry.amount_rial > 0, LedgerEntry.amount_rial))), 0
                ),
                func.coalesce(
                    func.sum(case((LedgerEntry.amount_rial < 0, -LedgerEntry.amount_rial))), 0
                ),
            )
            .join(Transaction, Transaction.id == LedgerEntry.transaction_id)
            .where(
                LedgerEntry.user_id == self.user_id,
                Transaction.status == TransactionStatus.POSTED,
                Transaction.kind.not_in([TransactionKind.REVERSAL, TransactionKind.TRANSFER]),
                Transaction.occurred_on.between(start, end),
            )
        ).one()
        return CashFlowReport(
            start=start,
            end=end,
            inflow_rial=int(inflow),
            outflow_rial=int(outflow),
            net_rial=int(inflow) - int(outflow),
        )

    # ----------------------------------------------------------- upcoming (R-14)
    def upcoming(self, direction: DebtDirection, until: date) -> UpcomingReport:
        with self.read():
            return self._upcoming(direction, until)

    def _upcoming(self, direction: DebtDirection, until: date) -> UpcomingReport:
        debts = (
            self.session.execute(
                select(Debt).where(
                    Debt.user_id == self.user_id,
                    Debt.direction == direction,
                    Debt.status.in_([DebtStatus.OPEN, DebtStatus.PARTIAL]),
                )
            )
            .scalars()
            .all()
        )
        cheques = (
            self.session.execute(
                select(Cheque)
                .where(
                    Cheque.user_id == self.user_id,
                    Cheque.direction == CHEQUE_DIRECTION_FOR[direction],
                    Cheque.status == ChequeStatus.PENDING,
                )
                .order_by(Cheque.due_date, Cheque.created_at, Cheque.id)
            )
            .scalars()
            .all()
        )
        left = {d.id: d.original_amount_rial - d.settled_amount_rial for d in debts}
        items: list[UpcomingItem] = []
        for cheque in cheques:
            amount = cheque.amount_rial
            if cheque.debt_id is not None and cheque.debt_id in left:
                # A cheque linked to an open debt only covers what is still owed (no double count).
                amount = min(amount, left[cheque.debt_id])
                left[cheque.debt_id] -= amount
            if amount > 0:
                items.append(
                    UpcomingItem(
                        source="cheque",
                        id=cheque.id,
                        party_id=cheque.party_id,
                        due_date=cheque.due_date,
                        amount_rial=amount,
                    )
                )
        for debt in debts:
            if left[debt.id] > 0:
                items.append(
                    UpcomingItem(
                        source="debt",
                        id=debt.id,
                        party_id=debt.party_id,
                        due_date=debt.due_date,
                        amount_rial=left[debt.id],
                    )
                )
        items.sort(key=lambda i: (i.due_date is None, i.due_date or date.max, i.source, str(i.id)))
        total = sum(i.amount_rial for i in items if i.due_date is not None and i.due_date <= until)
        undated = sum(i.amount_rial for i in items if i.due_date is None)
        return UpcomingReport(
            direction=direction,
            until=until,
            items=items,
            total_rial=total,
            undated_total_rial=undated,
        )

    # ----------------------------------------------------------------- monthly
    def monthly_summary(self, jalali_year: int, jalali_month: int) -> MonthlySummary:
        with self.read():
            start, end = jalali_month_range(jalali_year, jalali_month)
            prev_start, prev_end = jalali_month_range(
                *previous_jalali_month(jalali_year, jalali_month)
            )
            current = self._profit_and_loss(start, end)
            previous = self._profit_and_loss(prev_start, prev_end)
            return MonthlySummary(
                jalali_year=jalali_year,
                jalali_month=jalali_month,
                start=start,
                end=end,
                income_rial=current.income_rial,
                expense_rial=current.expense_rial,
                profit_rial=current.profit_rial,
                net_cash_flow_rial=self._cash_flow(start, end).net_rial,
                income_change_percent=percent_change(current.income_rial, previous.income_rial),
                expense_change_percent=percent_change(current.expense_rial, previous.expense_rial),
            )

    def end_of_current_month(self) -> date:
        """Last day of the current Jalali month (Tehran calendar)."""
        j = gregorian_to_jalali(self.today())
        return jalali_month_range(j.year, j.month)[1]

    # ------------------------------------------------------------------ series
    def income_expense_series(self, months: int = 6) -> list[IncomeExpensePoint]:
        """Income and expense of the last `months` Jalali months (oldest first, current last)."""
        months = max(1, min(months, 24))
        with self.read():
            current = gregorian_to_jalali(self.today())
            keys = [(current.year, current.month)]
            while len(keys) < months:
                keys.append(previous_jalali_month(*keys[-1]))
            points = []
            for year, month in reversed(keys):
                start, end = jalali_month_range(year, month)
                pnl = self._profit_and_loss(start, end)
                points.append(
                    IncomeExpensePoint(
                        jalali_year=year,
                        jalali_month=month,
                        start=start,
                        end=end,
                        income_rial=pnl.income_rial,
                        expense_rial=pnl.expense_rial,
                    )
                )
            return points

    # --------------------------------------------------------------- dashboard
    def due_today(self) -> DueTodayReport:
        """FR-09 (v0.7.2.5): due-or-overdue payables — pending ISSUED cheques
        and open PAYABLE debts with due_date <= today. Received cheques and
        receivables are money coming IN; the user is not chased about those.
        A cheque already tied to a debt is skipped (asking twice about one
        payment would double-count)."""
        with self.read():
            today = self.today()
            cheques = self.session.execute(
                select(Cheque)
                .where(
                    Cheque.user_id == self.user_id,
                    Cheque.status == ChequeStatus.PENDING,
                    Cheque.direction == ChequeDirection.ISSUED,
                    Cheque.due_date <= today,
                    Cheque.debt_id.is_(None),
                )
                .order_by(Cheque.due_date, Cheque.created_at)
            ).scalars()
            debt_ids_with_cheque = set(
                self.session.execute(
                    select(Cheque.debt_id).where(
                        Cheque.user_id == self.user_id, Cheque.debt_id.is_not(None)
                    )
                ).scalars()
            )
            debts = self.session.execute(
                select(Debt)
                .where(
                    Debt.user_id == self.user_id,
                    Debt.direction == DebtDirection.PAYABLE,
                    Debt.status.in_([DebtStatus.OPEN, DebtStatus.PARTIAL]),
                    Debt.due_date.is_not(None),
                    Debt.due_date <= today,
                )
                .order_by(Debt.due_date, Debt.created_at)
            ).scalars()

            items = [
                *(
                    DueTodayItem(
                        source="cheque",
                        id=c.id,
                        party_id=c.party_id,
                        amount_rial=c.amount_rial,
                        due_date=c.due_date,
                        description=c.description,
                        bank_name=c.bank_name,
                    )
                    for c in cheques
                ),
                *(
                    DueTodayItem(
                        source="debt",
                        id=d.id,
                        party_id=d.party_id,
                        amount_rial=d.original_amount_rial - d.settled_amount_rial,
                        due_date=cast("date", d.due_date),
                        description=d.description,
                    )
                    for d in debts
                    if d.id not in debt_ids_with_cheque
                ),
            ]
            return DueTodayReport(
                today=today,
                items=items,
                total_rial=sum(i.amount_rial for i in items),
            )

    def dashboard(self) -> DashboardView:
        """Everything the dashboard shows, read in ONE transaction so the numbers agree."""
        with self.read():
            today = self.today()
            j = gregorian_to_jalali(today)
            start, end = jalali_month_range(j.year, j.month)
            prev = jalali_month_range(*previous_jalali_month(j.year, j.month))
            now_pnl = self._profit_and_loss(start, end)
            prev_pnl = self._profit_and_loss(*prev)

            owed = dict(
                self.session.execute(
                    select(
                        Debt.direction,
                        func.sum(Debt.original_amount_rial - Debt.settled_amount_rial),
                    )
                    .where(
                        Debt.user_id == self.user_id,
                        Debt.status.in_([DebtStatus.OPEN, DebtStatus.PARTIAL]),
                    )
                    .group_by(Debt.direction)
                ).all()
            )
            cheques = self.session.execute(
                select(Cheque)
                .where(Cheque.user_id == self.user_id, Cheque.status == ChequeStatus.PENDING)
                .order_by(Cheque.due_date, Cheque.created_at)
                .limit(5)
            ).scalars()
            debts = self.session.execute(
                select(Debt)
                .where(
                    Debt.user_id == self.user_id,
                    Debt.status.in_([DebtStatus.OPEN, DebtStatus.PARTIAL]),
                )
                .order_by(Debt.due_date.asc().nulls_last(), Debt.created_at)
                .limit(5)
            ).scalars()
            return DashboardView(
                today=today,
                today_jalali=format_jalali(today),
                total_balance_rial=self._total_balance(),
                jalali_year=j.year,
                jalali_month=j.month,
                month_income_rial=now_pnl.income_rial,
                month_expense_rial=now_pnl.expense_rial,
                income_change_percent=percent_change(now_pnl.income_rial, prev_pnl.income_rial),
                expense_change_percent=percent_change(now_pnl.expense_rial, prev_pnl.expense_rial),
                payable_remaining_rial=int(owed.get(DebtDirection.PAYABLE, 0)),
                receivable_remaining_rial=int(owed.get(DebtDirection.RECEIVABLE, 0)),
                upcoming_cheques=[
                    UpcomingChequeView(cheque=cheque_view(c), days_until=(c.due_date - today).days)
                    for c in cheques
                ],
                debts=[debt_view(d) for d in debts],
                recent_transactions=LedgerService(self.session, self.ctx)
                .list_transactions_in_read(page_size=8)
                .items,
            )
