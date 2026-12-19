/**
 * Typed TanStack Query hooks for the phase-4 resources. Types come from the
 * generated schema (src/api/schema.d.ts). Money travels as integer rials in a
 * JSON number; rialToApi converts the BigInt the form holds into a safe number.
 *
 * Idempotency-Key is attached on every financial write (docs/05 §5.1). The key
 * is generated once per submission attempt and reused only when the same intent
 * is retried after a network failure — here the mutation caller controls that.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiListRequest, apiRequest } from './client'
import { newIdempotencyKey } from './idempotency'
import { rialToApi } from '@/lib/rial'
import type { components } from '@/api/schema'

type S = components['schemas']
export type DashboardView = S['DashboardView']
export type TransactionView = S['TransactionView']
export type TransactionResult = S['TransactionResult']
export type AccountView = S['AccountView']
export type ChequeView = S['ChequeView']
export type ChequeResult = S['ChequeResult']
export type PartyView = S['PartyView']
export type DebtView = S['DebtView']
export type DebtResult = S['DebtResult']
export type CategoryView = S['CategoryView']
export type IncomeExpensePoint = S['IncomeExpensePoint']
export type MonthlySummary = S['MonthlySummary']
export type CashFlowReport = S['CashFlowReport']
export type ProfitLossReport = S['ProfitLossReport']
export type UpcomingReport = S['UpcomingReport']
export type UpcomingItem = S['UpcomingItem']
export type DueTodayReport = S['DueTodayReport']
export type DueTodayItem = S['DueTodayItem']
export type CategoryTotal = S['CategoryTotal']
export type TransactionKind = S['TransactionKind']
export type TransactionStatus = S['TransactionStatus']
export type AccountType = S['AccountType']
export type ChequeDirection = S['ChequeDirection']
export type ChequeStatus = S['ChequeStatus']
export type PartyType = S['PartyType']
export type DebtDirection = S['DebtDirection']
export type DebtOrigin = S['DebtOrigin']
export type DebtStatus = S['DebtStatus']
export type CategoryKind = S['CategoryKind']

// ---------------------------------------------------------------------------
// Dashboard + reports
// ---------------------------------------------------------------------------

export function useDashboard() {
  return useQuery({
    queryKey: ['dashboard'],
    queryFn: async () => (await apiRequest<DashboardView>('/dashboard')).data,
    staleTime: 30_000,
  })
}

/** FR-09: due-or-overdue payables the user is asked about on app open. */
export function useDueToday() {
  return useQuery({
    queryKey: ['due-today'],
    queryFn: async () => (await apiRequest<DueTodayReport>('/due-today')).data,
    staleTime: 30_000,
  })
}

export function useIncomeExpenseSeries(months = 6) {
  return useQuery({
    queryKey: ['reports', 'income-expense-series', months],
    queryFn: async () =>
      (await apiListRequest<IncomeExpensePoint>(`/reports/income-expense-series?months=${months}`))
        .data,
    staleTime: 60_000,
  })
}

/** Monthly summary for one Jalali month (docs/05 §گزارش ماهانه). */
export function useMonthlySummary(jalaliYear: number, jalaliMonth: number) {
  return useQuery({
    queryKey: ['reports', 'monthly', jalaliYear, jalaliMonth],
    queryFn: async () =>
      (
        await apiRequest<MonthlySummary>(
          `/reports/monthly?jalali_year=${jalaliYear}&jalali_month=${jalaliMonth}`,
        )
      ).data,
    staleTime: 60_000,
  })
}

/** Cash actually moved through accounts in an ISO date range (transfers excluded). */
export function useCashFlow(from: string, to: string, enabled = true) {
  return useQuery({
    queryKey: ['reports', 'cash-flow', from, to],
    queryFn: async () =>
      (await apiRequest<CashFlowReport>(`/reports/cash-flow?from=${from}&to=${to}`)).data,
    staleTime: 60_000,
    enabled,
  })
}

/** Recorded income/expense for an ISO date range (R-15: never the cash difference). */
export function useProfitLoss(from: string, to: string, enabled = true) {
  return useQuery({
    queryKey: ['reports', 'profit-loss', from, to],
    queryFn: async () =>
      (await apiRequest<ProfitLossReport>(`/reports/profit-loss?from=${from}&to=${to}`)).data,
    staleTime: 60_000,
    enabled,
  })
}

/** Upcoming obligations (payable) or expected inflows (receivable) until an ISO date. */
export function useObligations(until: string, direction: DebtDirection) {
  return useQuery({
    queryKey: ['reports', 'obligations', until, direction],
    queryFn: async () =>
      (
        await apiRequest<UpcomingReport>(
          `/reports/obligations?until=${until}&direction=${direction}`,
        )
      ).data,
    staleTime: 60_000,
  })
}

// ---------------------------------------------------------------------------
// Transactions
// ---------------------------------------------------------------------------

export interface TransactionFilters {
  kind?: TransactionKind
  account_id?: string
  category_id?: string
  party_id?: string
  from?: string
  to?: string
  /** Free-text search over description and party name (header search). */
  q?: string
  include_voided?: boolean
  page?: number
  page_size?: number
}

function filtersToQuery(filters: TransactionFilters): string {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(filters)) {
    if (v === undefined || v === null || v === '') continue
    params.set(k, String(v))
  }
  const qs = params.toString()
  return qs ? `?${qs}` : ''
}

export function useTransactions(filters: TransactionFilters = {}) {
  return useQuery({
    queryKey: ['transactions', filters],
    queryFn: async () =>
      (await apiListRequest<TransactionView>(`/transactions${filtersToQuery(filters)}`)).data,
    staleTime: 15_000,
  })
}

export interface CreateTransactionInput {
  kind: 'income' | 'expense'
  amount_rial: bigint
  occurred_on: string
  account_id: string
  category_id: string
  party_id?: string
  description?: string
}

export function useCreateTransaction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateTransactionInput) => {
      const body: Record<string, unknown> = {
        kind: input.kind,
        amount_rial: rialToApi(input.amount_rial),
        occurred_on: input.occurred_on,
        account_id: input.account_id,
        category_id: input.category_id,
      }
      if (input.party_id) body.party_id = input.party_id
      if (input.description) body.description = input.description
      return (
        await apiRequest<TransactionResult>('/transactions', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['accounts'] })
      qc.invalidateQueries({ queryKey: ['reports'] })
    },
  })
}

export interface CreateTransferInput {
  from_account_id: string
  to_account_id: string
  amount_rial: bigint
  occurred_on: string
  description?: string
}

export function useCreateTransfer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateTransferInput) => {
      const body: Record<string, unknown> = {
        from_account_id: input.from_account_id,
        to_account_id: input.to_account_id,
        amount_rial: rialToApi(input.amount_rial),
        occurred_on: input.occurred_on,
      }
      if (input.description) body.description = input.description
      return (
        await apiRequest<TransactionResult>('/transfers', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['accounts'] })
    },
  })
}

export function useVoidTransaction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      (
        await apiRequest<TransactionResult>(`/transactions/${id}/void`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify({ reason }),
        })
      ).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['transactions'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['accounts'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Accounts
// ---------------------------------------------------------------------------

export function useAccounts() {
  return useQuery({
    queryKey: ['accounts'],
    queryFn: async () => (await apiListRequest<AccountView>('/accounts')).data,
    staleTime: 30_000,
  })
}

export interface CreateAccountInput {
  name: string
  type: AccountType
  opening_balance_rial: bigint
}

export function useCreateAccount() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateAccountInput) =>
      (
        await apiRequest<AccountView>('/accounts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name: input.name,
            type: input.type,
            opening_balance_rial: rialToApi(input.opening_balance_rial),
          }),
        })
      ).data,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['accounts'] }),
  })
}

// ---------------------------------------------------------------------------
// Cheques
// ---------------------------------------------------------------------------

export interface ChequeFilters {
  direction?: ChequeDirection
  status?: ChequeStatus
  due_before?: string
  page?: number
  page_size?: number
}

export function useCheques(filters: ChequeFilters = {}) {
  return useQuery({
    queryKey: ['cheques', filters],
    queryFn: async () => {
      const params = new URLSearchParams()
      for (const [k, v] of Object.entries(filters)) {
        if (v === undefined || v === null || v === '') continue
        params.set(k, String(v))
      }
      const qs = params.toString()
      return (await apiListRequest<ChequeView>(`/cheques${qs ? `?${qs}` : ''}`)).data
    },
    staleTime: 15_000,
  })
}

export interface CreateChequeInput {
  direction: ChequeDirection
  amount_rial: bigint
  bank_name: string
  cheque_number: string
  due_date: string
  party_id: string
  /** Exactly one of debt_id or category_id must be set. */
  debt_id?: string
  category_id?: string
  account_id?: string
  description?: string
}

export function useCreateCheque() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateChequeInput) => {
      const body: Record<string, unknown> = {
        direction: input.direction,
        amount_rial: rialToApi(input.amount_rial),
        bank_name: input.bank_name,
        cheque_number: input.cheque_number,
        due_date: input.due_date,
        party_id: input.party_id,
      }
      if (input.debt_id) body.debt_id = input.debt_id
      if (input.category_id) body.category_id = input.category_id
      if (input.account_id) body.account_id = input.account_id
      if (input.description) body.description = input.description
      return (
        await apiRequest<ChequeResult>('/cheques', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['cheques'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['debts'] })
    },
  })
}

/** FR-09 (v0.7.2.5): clear (وصول) a due cheque — money leaves the account. */
export function useClearCheque() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      cheque_id: string
      account_id: string
      category_id?: string
      cleared_on?: string
    }) => {
      const body: Record<string, unknown> = {
        account_id: input.account_id,
        cleared_on: input.cleared_on ?? new Date().toISOString().slice(0, 10),
      }
      if (input.category_id) body.category_id = input.category_id
      return (
        await apiRequest<ChequeResult>(`/cheques/${input.cheque_id}/clear`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['cheques'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['due-today'] })
      qc.invalidateQueries({ queryKey: ['transactions'] })
    },
  })
}

/** FR-09 (v0.7.2.5): bounce a due cheque — no money moves; it becomes برگشتی. */
export function useBounceCheque() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (chequeId: string) =>
      (
        await apiRequest<ChequeResult>(`/cheques/${chequeId}/bounce`, {
          method: 'POST',
          headers: { 'Idempotency-Key': newIdempotencyKey() },
        })
      ).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['cheques'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['due-today'] })
    },
  })
}

/** FR-09 (v0.7.2.5): settle an open payable — money leaves the account. */
export function useSettleDebt() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: {
      debt_id: string
      account_id: string
      amount_rial: bigint
      paid_on?: string
    }) =>
      (
        await apiRequest<DebtResult>(`/debts/${input.debt_id}/settlements`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify({
            account_id: input.account_id,
            amount_rial: rialToApi(input.amount_rial),
            paid_on: input.paid_on ?? new Date().toISOString().slice(0, 10),
          }),
        })
      ).data,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['debts'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['due-today'] })
      qc.invalidateQueries({ queryKey: ['transactions'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Parties
// ---------------------------------------------------------------------------

export function useParties() {
  return useQuery({
    queryKey: ['parties'],
    queryFn: async () => (await apiListRequest<PartyView>('/parties')).data,
    staleTime: 60_000,
  })
}

export interface CreatePartyInput {
  name: string
  type: PartyType
  phone?: string
  note?: string
}

export function useCreateParty() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreatePartyInput) => {
      const body: Record<string, unknown> = { name: input.name, type: input.type }
      if (input.phone) body.phone = input.phone
      if (input.note) body.note = input.note
      return (
        await apiRequest<PartyView>('/parties', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['parties'] }),
  })
}

/**
 * Resolves a free-text party name to a party id. The user never has to open a
 * "parties" page: they just type a name. We reuse an existing party with the
 * same name (case/whitespace-insensitive) when one exists, otherwise create a
 * new one. Returns the id so the caller can attach it to a cheque/debt.
 *
 * `type` defaults to "person"; a name containing شرکت/بنگاه/بانک hints a
 * company, matching how users naturally write Iranian business names.
 */
export function useResolveParty() {
  const parties = useParties()
  const createParty = useCreateParty()
  return async function resolveParty(
    rawName: string,
    type: PartyType = inferPartyType(rawName),
  ): Promise<string> {
    const name = rawName.trim()
    const existing = (parties.data ?? []).find(
      (p) => p.name.trim().toLowerCase() === name.toLowerCase(),
    )
    if (existing) return existing.id
    const created = await createParty.mutateAsync({ name, type })
    return created.id
  }
}

const COMPANY_HINTS = ['شرکت', 'بنگاه', 'بانک', 'صنایع', 'گروه', 'پخش', 'فروشگاه']

export function inferPartyType(name: string): PartyType {
  const n = name.trim().toLowerCase()
  return COMPANY_HINTS.some((h) => n.includes(h.toLowerCase())) ? 'company' : 'person'
}

// ---------------------------------------------------------------------------
// Debts
// ---------------------------------------------------------------------------

export interface DebtFilters {
  direction?: DebtDirection
  status?: DebtStatus
  party_id?: string
  due_before?: string
  page?: number
  page_size?: number
}

export function useDebts(filters: DebtFilters = {}) {
  return useQuery({
    queryKey: ['debts', filters],
    queryFn: async () => {
      const params = new URLSearchParams()
      for (const [k, v] of Object.entries(filters)) {
        if (v === undefined || v === null || v === '') continue
        params.set(k, String(v))
      }
      const qs = params.toString()
      return (await apiListRequest<DebtView>(`/debts${qs ? `?${qs}` : ''}`)).data
    },
    staleTime: 15_000,
  })
}

export interface CreateDebtInput {
  party_id: string
  direction: DebtDirection
  amount_rial: bigint
  issued_on: string
  origin: DebtOrigin
  recognize_in_pnl: boolean
  category_id?: string
  due_date?: string
  description?: string
  principal_account_id?: string
}

export function useCreateDebt() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (input: CreateDebtInput) => {
      const body: Record<string, unknown> = {
        party_id: input.party_id,
        direction: input.direction,
        amount_rial: rialToApi(input.amount_rial),
        issued_on: input.issued_on,
        origin: input.origin,
        recognize_in_pnl: input.recognize_in_pnl,
      }
      if (input.category_id) body.category_id = input.category_id
      if (input.due_date) body.due_date = input.due_date
      if (input.description) body.description = input.description
      if (input.principal_account_id) body.principal_account_id = input.principal_account_id
      return (
        await apiRequest<DebtResult>('/debts', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': newIdempotencyKey(),
          },
          body: JSON.stringify(body),
        })
      ).data
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['debts'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    },
  })
}

// ---------------------------------------------------------------------------
// Categories
// ---------------------------------------------------------------------------

export function useCategories(kind?: CategoryKind) {
  return useQuery({
    queryKey: ['categories', kind],
    queryFn: async () => {
      const qs = kind ? `?kind=${kind}` : ''
      return (await apiListRequest<CategoryView>(`/categories${qs}`)).data
    },
    staleTime: 5 * 60_000,
  })
}
