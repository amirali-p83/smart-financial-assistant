/**
 * Reports page (phase 6, docs/05 «گزارش‌ها»): five report tabs over the
 * read-only report endpoints —
 *  - درآمد و هزینه: monthly income/expense bar chart (GET /reports/income-expense-series)
 *  - ماهانه: one Jalali month at a glance (GET /reports/monthly)
 *  - جریان نقدی: cash actually moved in a date range (GET /reports/cash-flow)
 *  - سود و زیان: recorded income/expense with category breakdown (GET /reports/profit-loss)
 *  - تعهدات آینده: upcoming cheques/debts or expected inflows (GET /reports/obligations)
 *
 * Money amounts are integer rials (JSON numbers); totals are summed with BigInt.
 * Dates are entered in Jalali and sent to the API as Gregorian ISO (ADR-0005).
 */

import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { DateField } from '@/components/ui/DateField'
import { Money } from '@/components/ui/Money'
import { PageHeader } from '@/components/ui/PageHeader'
import { SegmentedControl, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import {
  useCashFlow,
  useIncomeExpenseSeries,
  useMonthlySummary,
  useObligations,
  useParties,
  useProfitLoss,
} from '@/api/resources'
import type { CashFlowReport, DebtDirection, ProfitLossReport, UpcomingItem } from '@/api/resources'
import { formatToman, toPersianDigits } from '@/lib/format'
import { isoToJalali, jalaliMonthLength, jalaliToIso } from '@/lib/jalali'
import { jalaliYearMonthLabel, DEBT_DIRECTION_LABELS } from '@/lib/labels'

// ---------------------------------------------------------------------------
// Jalali month navigation helpers (fixture arithmetic, ADR-0005)
// ---------------------------------------------------------------------------

/** Length of a Jalali month from the fixture-backed jalaliMonthLength. */
function monthLen(jy: number, jm: number): number {
  return jalaliMonthLength(jy, jm) ?? 29
}

function todayJalali(): [number, number] {
  const parts = isoToJalali(new Date().toISOString().slice(0, 10))
  return parts ? [parts[0], parts[1]] : [1405, 9]
}

function shiftMonth([jy, jm]: [number, number], delta: number): [number, number] {
  const zero = jy * 12 + (jm - 1) + delta
  return [Math.floor(zero / 12), (zero % 12) + 1]
}

// ---------------------------------------------------------------------------
// Tabs
// ---------------------------------------------------------------------------

const TABS = [
  { value: 'income-expense', label: 'درآمد و هزینه' },
  { value: 'monthly', label: 'ماهانه' },
  { value: 'cash-flow', label: 'جریان نقدی' },
  { value: 'profit-loss', label: 'سود و زیان' },
  { value: 'obligations', label: 'تعهدات آینده' },
] as const

type Tab = (typeof TABS)[number]['value']

export function ReportsPage() {
  const [tab, setTab] = useState<Tab>('income-expense')

  return (
    <div>
      <PageHeader title="گزارش‌ها" description="تحلیل درآمد، هزینه، جریان نقدی و تعهدات." />
      <div className="mb-4">
        <SegmentedControl ariaLabel="نوع گزارش" options={TABS} value={tab} onChange={setTab} />
      </div>

      {tab === 'income-expense' && <IncomeExpenseTab />}
      {tab === 'monthly' && <MonthlyTab />}
      {tab === 'cash-flow' && <RangeReportTab kind="cash-flow" />}
      {tab === 'profit-loss' && <RangeReportTab kind="profit-loss" />}
      {tab === 'obligations' && <ObligationsTab />}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Tab 1 — income/expense chart (unchanged behaviour from the old page)
// ---------------------------------------------------------------------------

const RANGES = [
  { value: '6', label: '۶ ماه' },
  { value: '12', label: '۱۲ ماه' },
  { value: '24', label: '۲۴ ماه' },
] as const

function IncomeExpenseTab() {
  const [months, setMonths] = useState<(typeof RANGES)[number]['value']>('12')
  const series = useIncomeExpenseSeries(Number(months))

  const rows = series.data ?? []
  const totals = rows.reduce(
    (acc, p) => ({
      income: acc.income + BigInt(p.income_rial),
      expense: acc.expense + BigInt(p.expense_rial),
    }),
    { income: 0n, expense: 0n },
  )

  return (
    <div>
      <div className="mb-3">
        <SegmentedControl ariaLabel="بازه" options={RANGES} value={months} onChange={setMonths} />
      </div>

      <section className="rounded-card bg-white p-4 shadow-card">
        <h2 className="mb-3 text-base font-extrabold">درآمد و هزینه</h2>
        {series.isPending ? (
          <Skeleton className="h-64" />
        ) : series.isError ? (
          <ErrorState message="بارگذاری گزارش ناموفق بود." onRetry={() => void series.refetch()} />
        ) : rows.length === 0 ? (
          <EmptyState title="داده‌ای نیست" message="تراکنشی در این بازه ثبت نشده است." />
        ) : (
          <div className="h-72" dir="ltr">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={rows.map((p) => ({
                  label: jalaliYearMonthLabel(p.jalali_year, p.jalali_month),
                  income: p.income_rial,
                  expense: p.expense_rial,
                }))}
                margin={{ top: 8, right: 8, bottom: 0, left: 8 }}
              >
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#E1EAF1" />
                <XAxis
                  dataKey="label"
                  tick={{ fontSize: 12, fill: '#5B6F8A' }}
                  tickLine={false}
                  axisLine={{ stroke: '#E1EAF1' }}
                />
                <YAxis
                  width={72}
                  tick={{ fontSize: 11, fill: '#5B6F8A' }}
                  tickLine={false}
                  axisLine={false}
                  tickFormatter={(v: number) => formatToman(BigInt(v)).replace(/[,٫]/g, '')}
                />
                <Tooltip
                  cursor={{ fill: '#EBFBF6' }}
                  contentStyle={{ borderRadius: 12, border: '1px solid #E1EAF1', fontSize: 12 }}
                  formatter={(value, name) => [
                    `${formatToman(BigInt(Number(value)))} تومان`,
                    name === 'income' ? 'درآمد' : 'هزینه',
                  ]}
                />
                <Bar dataKey="income" name="income" fill="#07A06A" radius={[4, 4, 0, 0]} maxBarSize={32} />
                <Bar
                  dataKey="expense"
                  name="expense"
                  fill="#FB223D"
                  radius={[4, 4, 0, 0]}
                  maxBarSize={32}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      {rows.length > 0 && (
        <section className="mt-4 rounded-card bg-white p-4 shadow-card">
          <h2 className="mb-3 text-base font-extrabold">خلاصهٔ بازه</h2>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-ink-500">
                <th className="py-2 text-start font-bold">ماه</th>
                <th className="py-2 text-start font-bold">درآمد</th>
                <th className="py-2 text-start font-bold">هزینه</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-surface-line">
              {/* newest month first (today at the top), matching the chart */}
              {[...rows].reverse().map((p) => (
                <tr key={`${p.jalali_year}-${p.jalali_month}`}>
                  <td className="py-2">{jalaliYearMonthLabel(p.jalali_year, p.jalali_month)}</td>
                  <td className="py-2 text-primary-700">
                    <Money rial={p.income_rial} showUnit={false} />
                  </td>
                  <td className="py-2 text-expense-500">
                    <Money rial={p.expense_rial} showUnit={false} />
                  </td>
                </tr>
              ))}
              <tr className="font-extrabold">
                <td className="py-2">جمع</td>
                <td className="py-2 text-primary-700">
                  <Money rial={Number(totals.income)} showUnit={false} />
                </td>
                <td className="py-2 text-expense-500">
                  <Money rial={Number(totals.expense)} showUnit={false} />
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}

// ---------------------------------------------------------------------------
// Tab 2 — monthly summary (one Jalali month at a glance)
// ---------------------------------------------------------------------------

function StatRow({ label, rial, tone }: { label: string; rial: number; tone?: 'good' | 'bad' }) {
  return (
    <tr>
      <td className="py-2">{label}</td>
      <td
        className={
          tone === 'good'
            ? 'py-2 text-primary-700'
            : tone === 'bad'
              ? 'py-2 text-expense-500'
              : 'py-2'
        }
      >
        <Money rial={rial} />
      </td>
    </tr>
  )
}

function MonthlyTab() {
  const [month, setMonth] = useState<[number, number]>(() => todayJalali())
  const summary = useMonthlySummary(month[0], month[1])
  const [jy, jm] = month

  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setMonth(shiftMonth(month, -1))}
          aria-label="ماه قبل"
          className="rounded-control border border-surface-line bg-white px-3 py-1.5 text-sm font-bold text-ink-600 hover:border-primary-400"
        >
          ماه قبل
        </button>
        <p className="text-base font-extrabold">{jalaliYearMonthLabel(jy, jm)}</p>
        <button
          type="button"
          onClick={() => setMonth(shiftMonth(month, 1))}
          aria-label="ماه بعد"
          className="rounded-control border border-surface-line bg-white px-3 py-1.5 text-sm font-bold text-ink-600 hover:border-primary-400"
        >
          ماه بعد
        </button>
      </div>

      <section className="rounded-card bg-white p-4 shadow-card">
        <h2 className="mb-3 text-base font-extrabold">خلاصهٔ ماه</h2>
        {summary.isPending ? (
          <Skeleton className="h-40" />
        ) : summary.isError ? (
          <ErrorState message="بارگذاری گزارش ناموفق بود." onRetry={() => void summary.refetch()} />
        ) : (
          <div>
            <table className="w-full text-sm">
              <tbody className="divide-y divide-surface-line">
                <StatRow label="درآمد" rial={summary.data.income_rial} tone="good" />
                <StatRow label="هزینه" rial={summary.data.expense_rial} tone="bad" />
                <StatRow
                  label="سود / زیان"
                  rial={summary.data.profit_rial}
                  tone={summary.data.profit_rial >= 0 ? 'good' : 'bad'}
                />
                <StatRow label="جریان نقدی خالص" rial={summary.data.net_cash_flow_rial} />
              </tbody>
            </table>
            <div className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-sm text-ink-500">
              <span>
                تغییر درآمد:{' '}
                {summary.data.income_change_percent === null ? (
                  '—'
                ) : (
                  <ChangeBadge percent={summary.data.income_change_percent} />
                )}
              </span>
              <span>
                تغییر هزینه:{' '}
                {summary.data.expense_change_percent === null ? (
                  '—'
                ) : (
                  <ChangeBadge percent={summary.data.expense_change_percent} />
                )}
              </span>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}

/** +/− percentage vs the previous month, Persian digits. */
function ChangeBadge({ percent }: { percent: number }) {
  const up = percent >= 0
  return (
    <bdi dir="ltr" className={up ? 'font-bold text-primary-700' : 'font-bold text-expense-500'}>
      {up ? '+' : '−'}
      {toPersianDigits(String(Math.abs(percent)))}٪
    </bdi>
  )
}

// ---------------------------------------------------------------------------
// Tabs 3 & 4 — range reports (cash flow, profit & loss) sharing a Jalali
// from/to picker built from the app's DateField.
// ---------------------------------------------------------------------------

function RangeReportTab({ kind }: { kind: 'cash-flow' | 'profit-loss' }) {
  const today = useMemo(() => new Date().toISOString().slice(0, 10), [])
  const defaultFrom = useMemo(() => {
    const [jy, jm] = todayJalali()
    return jalaliToIso(jy, jm, 1) ?? today
  }, [today])

  const [from, setFrom] = useState<string | null>(defaultFrom)
  const [to, setTo] = useState<string | null>(today)
  const [touched, setTouched] = useState(false)

  const valid = Boolean(from && to && from <= to)
  const showError = touched && !valid

  const cash = useCashFlow(from ?? '', to ?? '', kind === 'cash-flow' && valid)
  const pl = useProfitLoss(from ?? '', to ?? '', kind === 'profit-loss' && valid)

  return (
    <div>
      <section className="rounded-card bg-white p-4 shadow-card">
        <div className="grid gap-3 sm:grid-cols-2">
          <DateFieldRow
            label="از تاریخ"
            value={from}
            onChange={(v) => {
              setFrom(v)
              setTouched(true)
            }}
          />
          <DateFieldRow
            label="تا تاریخ"
            value={to}
            onChange={(v) => {
              setTo(v)
              setTouched(true)
            }}
          />
        </div>
        {showError && <p className="mt-2 text-sm text-expense-500">بازهٔ تاریخ معتبر نیست.</p>}
      </section>

      {valid && (
        <section className="mt-4 rounded-card bg-white p-4 shadow-card">
          {kind === 'cash-flow' ? (
            <CashFlowView
              isPending={cash.isPending}
              isError={cash.isError}
              onRetry={() => void cash.refetch()}
              data={cash.data}
            />
          ) : (
            <ProfitLossView
              isPending={pl.isPending}
              isError={pl.isError}
              onRetry={() => void pl.refetch()}
              data={pl.data}
            />
          )}
        </section>
      )}
    </div>
  )
}

/** DateField row for non-form usage (report filters). */
function DateFieldRow({
  label,
  value,
  onChange,
}: {
  label: string
  value: string | null
  onChange: (iso: string | null) => void
}) {
  return <DateField label={label} value={value} onChange={onChange} />
}

function CashFlowView({
  isPending,
  isError,
  onRetry,
  data,
}: {
  isPending: boolean
  isError: boolean
  onRetry: () => void
  data?: CashFlowReport
}) {
  if (isPending) return <Skeleton className="h-40" />
  if (isError) return <ErrorState message="بارگذاری گزارش ناموفق بود." onRetry={onRetry} />
  if (!data) return null
  return (
    <div>
      <h2 className="mb-3 text-base font-extrabold">جریان نقدی</h2>
      <p className="mb-3 text-xs text-ink-500">
        پولی که واقعاً از حساب‌ها عبور کرده؛ انتقال بین حساب‌های خودتان حساب نمی‌شود.
      </p>
      <table className="w-full text-sm">
        <tbody className="divide-y divide-surface-line">
          <StatRow label="ورودی نقدی" rial={data.inflow_rial} tone="good" />
          <StatRow label="خروجی نقدی" rial={data.outflow_rial} tone="bad" />
          <StatRow
            label="خالص"
            rial={data.net_rial}
            tone={data.net_rial >= 0 ? 'good' : 'bad'}
          />
        </tbody>
      </table>
    </div>
  )
}

function ProfitLossView({
  isPending,
  isError,
  onRetry,
  data,
}: {
  isPending: boolean
  isError: boolean
  onRetry: () => void
  data?: ProfitLossReport
}) {
  if (isPending) return <Skeleton className="h-40" />
  if (isError) return <ErrorState message="بارگذاری گزارش ناموفق بود." onRetry={onRetry} />
  if (!data) return null
  const incomeTotal = data.income_by_category.reduce((s, c) => s + BigInt(c.amount_rial), 0n)
  const expenseTotal = data.expense_by_category.reduce((s, c) => s + BigInt(c.amount_rial), 0n)
  return (
    <div>
      <h2 className="mb-3 text-base font-extrabold">سود و زیان</h2>
      <p className="mb-3 text-xs text-ink-500">
        فقط درآمد و هزینه‌های ثبت‌شده؛ از اختلاف نقدی محاسبه نمی‌شود.
      </p>
      <table className="w-full text-sm">
        <tbody className="divide-y divide-surface-line">
          <StatRow label="درآمد" rial={data.income_rial} tone="good" />
          <StatRow label="هزینه" rial={data.expense_rial} tone="bad" />
          <StatRow
            label="سود / زیان"
            rial={data.profit_rial}
            tone={data.profit_rial >= 0 ? 'good' : 'bad'}
          />
        </tbody>
      </table>

      {(data.income_by_category.length > 0 || data.expense_by_category.length > 0) && (
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          <CategoryBreakdown
            title="درآمد به تفکیک دسته"
            rows={data.income_by_category}
            total={incomeTotal}
            tone="good"
          />
          <CategoryBreakdown
            title="هزینه به تفکیک دسته"
            rows={data.expense_by_category}
            total={expenseTotal}
            tone="bad"
          />
        </div>
      )}
    </div>
  )
}

interface CategoryRow {
  category_id: string
  category_name: string
  amount_rial: number
}

function CategoryBreakdown({
  title,
  rows,
  total,
  tone,
}: {
  title: string
  rows: CategoryRow[]
  total: bigint
  tone: 'good' | 'bad'
}) {
  return (
    <section className="rounded-card border border-surface-line p-3">
      <h3 className="mb-2 text-sm font-extrabold">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-sm text-ink-400">داده‌ای ثبت نشده است.</p>
      ) : (
        <table className="w-full text-sm">
          <tbody className="divide-y divide-surface-line">
            {rows.map((c) => (
              <tr key={c.category_id}>
                <td className="py-1.5">{c.category_name}</td>
                <td className={tone === 'good' ? 'py-1.5 text-primary-700' : 'py-1.5 text-expense-500'}>
                  <Money rial={c.amount_rial} showUnit={false} />
                </td>
              </tr>
            ))}
            <tr className="font-extrabold">
              <td className="py-1.5">جمع</td>
              <td className={tone === 'good' ? 'py-1.5 text-primary-700' : 'py-1.5 text-expense-500'}>
                <Money rial={Number(total)} showUnit={false} />
              </td>
            </tr>
          </tbody>
        </table>
      )}
    </section>
  )
}

// ---------------------------------------------------------------------------
// Tab 5 — upcoming obligations / expected inflows
// ---------------------------------------------------------------------------

const OBLIGATION_DIRECTIONS = [
  { value: 'payable', label: 'تعهدات (بدهی)' },
  { value: 'receivable', label: 'درآمد انتظاری (مطالبات)' },
] as const

function ObligationsTab() {
  const [direction, setDirection] = useState<DebtDirection>('payable')
  const [until, setUntil] = useState<string | null>(null) // null = end of current Jalali month

  const [jy, jm] = todayJalali()
  const defaultUntil = jalaliToIso(jy, jm, monthLen(jy, jm)) ?? ''

  const report = useObligations(until ?? defaultUntil, direction)
  const parties = useParties()

  const partyNameOf = (id: string) => (parties.data ?? []).find((p) => p.id === id)?.name ?? '—'

  const items = report.data?.items ?? []

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-end gap-3">
        <div>
          <SegmentedControl
            ariaLabel="نوع"
            options={OBLIGATION_DIRECTIONS}
            value={direction}
            onChange={(v) => setDirection(v as DebtDirection)}
          />
        </div>
        <div className="min-w-40 flex-1 sm:max-w-56">
          <DateFieldRow
            label="تا تاریخ"
            value={until ?? defaultUntil}
            onChange={(v) => setUntil(v ?? defaultUntil)}
          />
        </div>
      </div>

      <section className="rounded-card bg-white p-4 shadow-card">
        <h2 className="mb-1 text-base font-extrabold">
          {direction === 'payable' ? 'تعهدات آینده' : 'درآمد انتظاری'}
        </h2>
        <p className="mb-3 text-xs text-ink-500">
          چک‌های در جریان و بدهی‌های باز بدون شمارش مضاعف (چکِ متصل به بدهی فقط تا مبلغ باقی‌مانده
          محاسبه می‌شود).
        </p>
        {report.isPending ? (
          <Skeleton className="h-40" />
        ) : report.isError ? (
          <ErrorState message="بارگذاری گزارش ناموفق بود." onRetry={() => void report.refetch()} />
        ) : items.length === 0 ? (
          <EmptyState
            title="موردی نیست"
            message={`در بازهٔ انتخاب‌شده ${DEBT_DIRECTION_LABELS[direction]}ی سررسیدشده‌ای وجود ندارد.`}
          />
        ) : (
          <div>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-ink-500">
                  <th className="py-2 text-start font-bold">نوع</th>
                  <th className="py-2 text-start font-bold">طرف مقابل</th>
                  <th className="py-2 text-start font-bold">سررسید</th>
                  <th className="py-2 text-start font-bold">مبلغ</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-line">
                {items.map((item: UpcomingItem) => (
                  <ObligationRow key={`${item.source}-${item.id}`} item={item} party={partyNameOf(item.party_id)} />
                ))}
              </tbody>
            </table>

            <div className="mt-3 border-t border-surface-line pt-3 text-sm">
              <p>
                جمع موارد دارای سررسید تا{' '}
                <bdi dir="ltr">{toPersianDigits(report.data.until)}</bdi>:{' '}
                <span className={direction === 'payable' ? 'text-expense-500' : 'text-primary-700'}>
                  <Money rial={report.data.total_rial} />
                </span>
              </p>
              {report.data.undated_total_rial > 0 && (
                <p className="mt-1 text-ink-500">
                  موارد بدون تاریخ سررسید (در جمع بالا حساب نمی‌شوند):{' '}
                  <Money rial={report.data.undated_total_rial} />
                </p>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  )
}

function ObligationRow({ item, party }: { item: UpcomingItem; party: string }) {
  const due = item.due_date ? isoToJalali(item.due_date) : null
  const dueLabel = due
    ? toPersianDigits(`${due[0]}/${String(due[1]).padStart(2, '0')}/${String(due[2]).padStart(2, '0')}`)
    : 'بدون تاریخ'
  return (
    <tr>
      <td className="py-2">{item.source === 'cheque' ? 'چک' : 'بدهی'}</td>
      <td className="py-2">{party}</td>
      <td className="py-2">
        <bdi dir="ltr">{dueLabel}</bdi>
      </td>
      <td className="py-2">
        <Money rial={item.amount_rial} />
      </td>
    </tr>
  )
}
