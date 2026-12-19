/**
 * Dashboard, rebuilt to match the uploaded design mockups (desktop.html /
 * code.html). All numbers come from GET /dashboard and GET
 * /reports/income-expense-series; nothing is hardcoded.
 *
 * Desktop layout (desktop.html):
 *   top bar → sky welcome banner → 4 pastel summary cards (emerald/rose/
 *   indigo/amber) → chart (7/12) + upcoming cheques (5/12) → smart assistant
 *   (7/12) + status summaries (5/12) → recent transactions table (7/12) +
 *   promo banner (5/12).
 *
 * Mobile layout (code.html): greeting with store avatar → emerald gradient
 * balance card → 2×2 white summary cards → upcoming cheques → debt summary.
 */

import clsx from 'clsx'
import { ArrowUp, Bot, Clock, Eye, EyeOff, Mic, Sparkles, Store, Wallet } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis } from 'recharts'
import { Link, useNavigate } from 'react-router-dom'
import { ApiStatusCard } from '@/components/ApiStatusCard'
import { Money } from '@/components/ui/Money'
import { Card, EmptyState, ErrorState, Skeleton, Spinner } from '@/components/ui/primitives'
import { SegmentedControl } from '@/components/ui/primitives'
import { VoiceRecorder } from '@/components/ui/VoiceRecorder'
import { useAuth } from '@/auth/useAuth'
import { PRO_CHECKOUT_ROUTE, usePro } from '@/pro/ProProvider'
import {
  useDashboard,
  useIncomeExpenseSeries,
  type DashboardView,
  type DebtView,
} from '@/api/resources'
import { formatToman, rialFromApi, toPersianDigits } from '@/lib/format'
import { TRANSACTION_KIND_LABELS, DEBT_DIRECTION_LABELS } from '@/lib/labels'

type UpcomingChequeView = DashboardView['upcoming_cheques'][number]

const MONTH_RANGES = [
  { value: '3', label: '۳ ماه اخیر' },
  { value: '6', label: '۶ ماه اخیر' },
  { value: '12', label: '۱۲ ماه اخیر' },
] as const

const JALALI_MONTH_NAMES = [
  'فروردین',
  'اردیبهشت',
  'خرداد',
  'تیر',
  'مرداد',
  'شهریور',
  'مهر',
  'آبان',
  'آذر',
  'دی',
  'بهمن',
  'اسفند',
] as const

export function DashboardPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const { isPro } = usePro()
  const dashboard = useDashboard()
  const [months, setMonths] = useState<(typeof MONTH_RANGES)[number]['value']>('6')
  const series = useIncomeExpenseSeries(Number(months))

  // Defensive: a response that isn't the expected shape must never crash the page.
  const view = dashboard.data && isDashboardView(dashboard.data) ? dashboard.data : null

  const firstName = user?.full_name?.trim().split(/\s+/)[0]
  const greeting = firstName ? `سلام، ${user?.full_name}` : 'سلام، خوش آمدید'

  return (
    <div className="space-y-4 md:space-y-5">
      {/* -------------------------------------------------- desktop: welcome banner */}
      <section
        aria-label="خوش‌آمدگویی"
        className="shadow-xs hidden items-center justify-between rounded-2xl border border-sky-100/70 bg-gradient-to-l from-sky-50 via-sky-50/40 to-white p-5 md:flex"
      >
        <div className="flex items-center gap-5">
          <div className="grid size-16 shrink-0 place-items-center rounded-2xl border border-sky-100 bg-white p-2.5 shadow-sm">
            <Store className="size-full text-sky-500" aria-hidden />
          </div>
          <div>
            <h1 className="text-xl font-extrabold text-ink-800">{greeting}</h1>
            <p className="mt-1 text-xs text-ink-500">وضعیت کسب‌وکار شما در یک نگاه</p>
          </div>
        </div>
      </section>

      {/* Compact API status strip (was a big card between the welcome banner and
          the summary cards — it pushed the dashboard content down and broke
          the desktop.html layout). Still shows connectivity at a glance. */}
      <ApiStatusCard compact />

      {/* -------------------------------------------------- mobile: greeting + balance (code.html) */}
      {view ? (
        <div className="md:hidden">
          <WelcomeHeader name={greeting} />
          <TotalBalanceCard view={view} />
        </div>
      ) : null}

      {/* -------------------------------------------------- summary cards */}
      {dashboard.isPending ? (
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20 md:h-28" />
          ))}
        </div>
      ) : dashboard.isError ? (
        <ErrorState
          message="بارگذاری خلاصهٔ داشبورد ناموفق بود."
          onRetry={() => void dashboard.refetch()}
        />
      ) : view ? (
        <section
          aria-label="خلاصه مالی"
          className="grid grid-cols-2 gap-2 md:grid-cols-4 md:gap-4"
        >
          {/* Shared expense card: white on mobile (code.html), rose pastel on desktop (desktop.html). */}
          <SummaryCard
            label="هزینه‌های ماه جاری"
            amount={<Money rial={view.month_expense_rial} showUnit={false} />}
            amountClass="text-expense-500 md:text-rose-600"
            cardClass="border-rose-50/80 bg-white md:border-rose-100/90 md:bg-rose-50/60"
            icon={<MobileExpenseIcon />}
          />
          {/* Mobile-only cards (code.html 2×2 grid). */}
          <SummaryCard
            label="درآمد ماه جاری"
            amount={<Money rial={view.month_income_rial} showUnit={false} />}
            amountClass="text-ink-900"
            cardClass="border-emerald-50/80 bg-white"
            icon={<MobileIncomeIcon />}
            className="md:hidden"
          />
          <SummaryCard
            label="مطالبات شما"
            amount={<Money rial={view.receivable_remaining_rial} showUnit={false} />}
            amountClass="text-amber-700"
            cardClass="border-amber-50/80 bg-white"
            icon={<MobileReceivableIcon />}
            className="md:hidden"
          />
          <SummaryCard
            label="بدهی‌های جاری"
            amount={<Money rial={view.payable_remaining_rial} showUnit={false} />}
            amountClass="text-indigo-700"
            cardClass="border-indigo-50/80 bg-white"
            icon={<MobileDebtIcon />}
            className="md:hidden"
          />
          {/* Desktop-only cards (desktop.html: pastel-tinted). */}
          <SummaryCard
            label="موجودی کل حساب‌ها"
            amount={<Money rial={view.total_balance_rial} showUnit={false} />}
            amountClass="text-ink-900"
            cardClass="border-emerald-100/90 bg-emerald-50/60"
            icon={<DesktopIcon tone="bg-primary-500"><Wallet className="size-3.5" aria-hidden /></DesktopIcon>}
            className="hidden md:flex"
          />
          <SummaryCard
            label="بدهی‌های جاری"
            amount={<Money rial={view.payable_remaining_rial} showUnit={false} />}
            amountClass="text-indigo-900"
            cardClass="border-indigo-100/90 bg-indigo-50/60"
            icon={<DesktopIcon tone="bg-debt-500"><Bot className="size-3.5" aria-hidden /></DesktopIcon>}
            className="hidden md:flex"
          />
          <SummaryCard
            label="مطالبات شما"
            amount={<Money rial={view.receivable_remaining_rial} showUnit={false} />}
            amountClass="text-amber-700"
            cardClass="border-amber-100/90 bg-amber-50/60"
            icon={<DesktopIcon tone="bg-receivable-500"><Store className="size-3.5" aria-hidden /></DesktopIcon>}
            className="hidden md:flex"
          />
        </section>
      ) : null}

      {/* -------------------------------------------------- chart + upcoming cheques */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="hidden md:block lg:col-span-7">
          <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3">
            <div className="flex items-center gap-4">
              <h2 className="text-xs font-bold text-ink-800">درآمد و هزینه‌ها</h2>
              <div className="flex items-center gap-3 text-[11px]">
                <span className="flex items-center gap-1.5 font-medium text-ink-700">
                  <span className="size-2.5 rounded-full bg-primary-500" aria-hidden />
                  درآمد
                </span>
                <span className="flex items-center gap-1.5 font-medium text-ink-700">
                  <span className="size-2.5 rounded-full bg-expense-500" aria-hidden />
                  هزینه
                </span>
              </div>
            </div>
            <SegmentedControl
              ariaLabel="بازهٔ نمودار"
              options={MONTH_RANGES}
              value={months}
              onChange={setMonths}
            />
          </div>
          {series.isPending ? (
            <Spinner />
          ) : series.isError ? (
            <ErrorState
              message="بارگذاری نمودار ناموفق بود."
              onRetry={() => void series.refetch()}
            />
          ) : series.data && series.data.length > 0 ? (
            <div className="h-44 pt-4" dir="ltr">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={series.data.map(toChartPoint)}
                  margin={{ top: 4, right: 4, bottom: 0, left: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#F1F5F9" />
                  <XAxis
                    dataKey="label"
                    tick={{ fontSize: 10, fill: '#94A3B8' }}
                    tickLine={false}
                    axisLine={{ stroke: '#F1F5F9' }}
                  />
                  <Tooltip
                    cursor={{ fill: '#F0FDF4' }}
                    contentStyle={{ borderRadius: 12, border: '1px solid #F1F5F9', fontSize: 12 }}
                    formatter={(value, name) => [
                      `${formatToman(BigInt(Number(value)))} تومان`,
                      name === 'income' ? 'درآمد' : 'هزینه',
                    ]}
                  />
                  <Bar
                    dataKey="income"
                    name="income"
                    fill="#10B981"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={16}
                  />
                  <Bar
                    dataKey="expense"
                    name="expense"
                    fill="#FB7185"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={16}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState
              title="داده‌ای نیست"
              message="هنوز تراکنشی برای نمایش نمودار ثبت نشده است."
            />
          )}
        </Card>

        {/* Mobile: upcoming cheques + debt summary right after the 2×2 grid
            (code.html). Desktop: cheques card in the 5/12 column. */}
        <div className="space-y-2 md:hidden">
          {view || dashboard.isPending ? (
            <UpcomingChecksMobile dashboard={dashboard} view={view} />
          ) : null}
          {view || dashboard.isPending ? <DebtsSummaryMobile view={view} /> : null}
        </div>

        <Card className="hidden md:block lg:col-span-5">
          <CardHeader title="چک‌های سررسید نزدیک" to="/cheques" />
          {dashboard.isPending ? (
            <Spinner />
          ) : view && view.upcoming_cheques.length > 0 ? (
            <ul className="space-y-3 pt-2">
              {view.upcoming_cheques.slice(0, 3).map((item) => (
                <li
                  key={item.cheque.id}
                  className="flex items-center justify-between border-b border-slate-50 pb-2 text-xs last:border-b-0 last:pb-0"
                >
                  <div>
                    <p className="text-[11px] font-bold text-ink-800">{item.cheque.bank_name}</p>
                    <p
                      className={clsx(
                        'mt-0.5 flex items-center gap-0.5 text-[10px]',
                        item.days_until <= 7 ? 'text-expense-500' : 'text-receivable-500',
                      )}
                    >
                      <Clock className="size-3" aria-hidden />
                      {toPersianDigits(String(Math.max(item.days_until, 0)))} روز تا سررسید
                    </p>
                  </div>
                  <Money
                    rial={item.cheque.amount_rial}
                    className="text-xs font-bold text-ink-700"
                  />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="چکی نیست" message="چکی با سررسید نزدیک ثبت نشده است." />
          )}
        </Card>
      </section>

      {/* -------------------------------------------------- smart assistant + status summaries (desktop) */}
      <section className="hidden grid-cols-1 gap-5 md:grid lg:grid-cols-12">
        <section
          aria-label="دستیار هوشمند"
          className="flex flex-col justify-between rounded-2xl border border-sky-100 bg-gradient-to-br from-cyan-50/70 via-sky-50/30 to-white p-4 lg:col-span-7"
        >
          <div>
            <div className="mb-3 flex items-center gap-2">
              <span className="grid size-5 place-items-center rounded-full bg-primary-500 text-[10px] text-white">
                <Mic className="size-3" aria-hidden />
              </span>
              <h2 className="text-xs font-bold text-ink-800">دستیار هوشمند</h2>
            </div>
            <div className="flex items-start gap-4">
              <div className="grid size-14 shrink-0 place-items-center rounded-2xl border border-sky-200 bg-sky-100">
                <Bot className="size-9 text-sky-600" aria-hidden />
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium leading-relaxed text-ink-700">
                  هر سوالی درباره وضعیت مالی کسب‌وکار خود دارید{' '}
                  <span className="font-bold text-sky-600">با صدا بگو.</span>
                </p>
              </div>
            </div>
          </div>
          <div className="mt-4 space-y-2">
            {isPro ? (
              <>
                <label className="relative block flex-1">
                  <span className="sr-only">پیام دستیار هوشمند</span>
                  <input
                    type="text"
                    placeholder="بنویسید یا میکروفون را نگه دارید…"
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        const v = (e.target as HTMLInputElement).value.trim()
                        if (v) navigate('/quick-entry', { state: { voiceText: v } })
                      }
                    }}
                    className="w-full rounded-full border border-slate-200 bg-white px-3 py-2 text-xs text-ink-700 placeholder:text-ink-400 focus:outline-none focus:ring-1 focus:ring-primary-500"
                  />
                </label>
                <VoiceRecorder
                  compact
                  onConfirm={(t) => navigate('/quick-entry', { state: { voiceText: t } })}
                />
              </>
            ) : (
              /* v0.7.4: assistant is Pro-only (symbolic) — the free dashboard
                 shows an upgrade card instead of the text/voice input. */
              <div className="flex flex-col items-center gap-3 rounded-2xl border border-dashed border-sky-200 bg-white/70 p-4 text-center">
                <p className="text-xs font-medium leading-relaxed text-ink-600">
                  دستیار هوشمند — ثبت با گفتار و زبان آزاد — ویژه‌ی اعضای پرو است.
                </p>
                <Link
                  to={PRO_CHECKOUT_ROUTE}
                  className="inline-flex items-center gap-1.5 rounded-full bg-primary-600 px-4 py-2 text-xs font-bold text-white shadow-sm transition-colors hover:bg-primary-700"
                >
                  <Sparkles className="size-3.5" aria-hidden />
                  خرید اشتراک پرو
                </Link>
              </div>
            )}
          </div>
        </section>

        <Card className="hidden lg:col-span-5 lg:block">
          <CardHeader title="خلاصه‌های وضعیت‌ها" to="/debts" />
          {dashboard.isPending ? (
            <Spinner />
          ) : view && view.debts.length > 0 ? (
            <ul className="space-y-3 pt-2">
              {view.debts.slice(0, 3).map((debt) => (
                <li
                  key={debt.id}
                  className="flex items-center justify-between border-b border-slate-50 pb-2 text-xs last:border-b-0 last:pb-0"
                >
                  <div className="flex items-center gap-1">
                    <span
                      className={clsx('size-1.5 shrink-0 rounded-full', debtDot(debt.status))}
                      aria-hidden
                    />
                    <div>
                      <p className="text-[11px] font-bold text-ink-800">
                        {debt.description?.trim() || DEBT_DIRECTION_LABELS[debt.direction]}
                      </p>
                      <p className="mt-0.5 text-[10px] font-medium text-ink-400">
                        {dueLabel(debt)}
                      </p>
                    </div>
                  </div>
                  <span
                    className={clsx(
                      'rounded-full px-2 py-0.5 text-[10px] font-medium',
                      debtTone(debt.status),
                    )}
                  >
                    <Money rial={debt.remaining_rial} showUnit={false} />
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title="موردی نیست" message="بدهی یا مطالبه‌ای ثبت نشده است." />
          )}
        </Card>
      </section>

      {/* -------------------------------------------------- recent transactions + promo (desktop) */}
      <section className="hidden grid-cols-1 gap-5 md:grid lg:grid-cols-12">
        <Card className="lg:col-span-7">
          <CardHeader title="تراکنش‌های اخیر" to="/transactions" />
          {dashboard.isPending ? (
            <Spinner />
          ) : view && view.recent_transactions.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-right text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-[10px] text-ink-400">
                    <th className="pb-2 font-medium">شرح</th>
                    <th className="pb-2 font-medium">مبلغ</th>
                    <th className="pb-2 font-medium">تاریخ</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50 text-[11px]">
                  {view.recent_transactions.slice(0, 5).map((tx) => (
                    <tr key={tx.id}>
                      <td className="py-2.5 font-medium text-ink-800">
                        {tx.description?.trim() || TRANSACTION_KIND_LABELS[tx.kind]}
                      </td>
                      <td className="py-2.5">
                        <SignedMoney rial={tx.amount_rial} kind={tx.kind} />
                      </td>
                      <td className="py-2.5 text-[10px] text-ink-400">
                        {tx.occurred_on_jalali}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              title="تراکنشی نیست"
              message="اولین تراکنش خود را از صفحهٔ تراکنش‌ها ثبت کنید."
            />
          )}
        </Card>

        <section
          aria-label="بنر تشویقی"
          className="relative flex flex-col items-center justify-between overflow-hidden rounded-2xl border border-emerald-100 bg-gradient-to-b from-emerald-50/70 to-emerald-100/50 p-4 text-center lg:col-span-5"
        >
          <div>
            <h3 className="text-sm font-bold leading-relaxed text-emerald-950">
              با برنامه‌ریزی امروز، فردای مطمئن‌تری بسازید.
            </h3>
            <p className="mt-1 text-[10px] text-emerald-700/80">دستیار مالی هوشمند کنار شماست.</p>
          </div>
          <div className="mt-4 flex items-center justify-center gap-2">
            <span className="shadow-xs grid size-14 place-items-center rounded-xl border border-emerald-200/50 bg-white p-2">
              <ArrowUp className="size-10 text-primary-500" aria-hidden />
            </span>
            <span className="shadow-xs grid size-14 place-items-center rounded-xl border border-emerald-200/50 bg-white p-2">
              <Store className="size-10 text-expense-400" aria-hidden />
            </span>
          </div>
        </section>
      </section>
    </div>
  )
}

// ----------------------------------------------------------------- mobile pieces

/** Mobile greeting row (code.html): 40×40 store avatar + «فرصت خوب رشد» tagline. */
function WelcomeHeader({ name }: { name: string }) {
  return (
    <section
      aria-label="خوش‌آمدگویی"
      className="my-1 flex items-center gap-2.5 px-1 md:hidden"
    >
      <div className="grid size-10 shrink-0 place-items-center rounded-xl border border-white bg-gradient-to-tr from-amber-100 to-sky-100 p-1 shadow-inner">
        <span className="text-2xl" aria-hidden>
          🏪
        </span>
      </div>
      <div>
        <h2 className="text-base font-extrabold leading-none tracking-tight text-ink-900">
          {name}
        </h2>
        <div className="mt-1 flex items-center gap-1">
          <span className="text-[11px]" aria-hidden>
            ☀️
          </span>
          <p className="text-[11px] font-normal leading-none text-ink-500">
            امروز یک فرصت خوب رشد کسب‌وکاره
          </p>
        </div>
      </div>
    </section>
  )
}

/** Mobile total balance gradient card (code.html). */
function TotalBalanceCard({ view }: { view: DashboardView }) {
  const [revealed, setRevealed] = useState(true)
  return (
    <section
      aria-label="موجودی کل"
      className="relative my-0.5 overflow-hidden rounded-2xl bg-gradient-to-b from-primary-600 to-primary-700 px-3.5 py-2.5 text-white shadow-md md:hidden"
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setRevealed((r) => !r)}
            aria-label={revealed ? 'مخفی کردن موجودی' : 'نمایش موجودی'}
            className="text-white/90 transition-opacity hover:opacity-100"
          >
            {revealed ? (
              <Eye className="size-4" aria-hidden />
            ) : (
              <EyeOff className="size-4" aria-hidden />
            )}
          </button>
          <span className="text-xs font-medium tracking-wide text-white">
            موجودی کل حساب‌ها
          </span>
        </div>
        <span className="grid size-5 place-items-center rounded-full bg-white/20 text-white">
          <Wallet className="size-3.5 -scale-x-100" aria-hidden />
        </span>
      </div>
      <p className="mt-1 text-center text-2xl font-black tracking-tight text-white drop-shadow-sm">
        {revealed ? (
          <>
            <Money rial={view.total_balance_rial} showUnit={false} />
            <span className="mr-1 text-[11px] font-normal text-white/90">تومان</span>
          </>
        ) : (
          <span className="text-white/80">••••••</span>
        )}
      </p>
      {revealed && view.income_change_percent !== null ? (
        <p className="mx-auto mt-1 flex w-fit items-center gap-1 rounded-full bg-white/20 px-2.5 py-0.5 text-[10px] font-medium text-white">
          <ArrowUp className="size-3 -scale-x-100 text-white" aria-hidden />
          {toPersianDigits(String(Math.abs(view.income_change_percent)))}٪+ نسبت به ماه قبل
        </p>
      ) : null}
    </section>
  )
}

/** Mobile 2×2 summary card icons (code.html): 20px tinted circles. */
function MobileIncomeIcon() {
  return (
    <span className="grid size-5 place-items-center rounded-full bg-primary-100 text-primary-600">
      <ArrowUp className="size-3 -scale-x-100" strokeWidth={2.5} aria-hidden />
    </span>
  )
}

function MobileExpenseIcon() {
  return (
    <span className="grid size-5 place-items-center rounded-full bg-expense-500 text-xs font-bold text-white shadow-sm">
      <span className="-mt-0.5">−</span>
    </span>
  )
}

function MobileReceivableIcon() {
  return (
    <span className="grid size-5 place-items-center rounded-full bg-receivable-50 text-xs text-receivable-500">
      <span aria-hidden>💰</span>
    </span>
  )
}

function MobileDebtIcon() {
  return (
    <span className="grid size-5 place-items-center rounded-full bg-debt-50 text-debt-500">
      <Wallet className="size-3" strokeWidth={2} aria-hidden />
    </span>
  )
}

function DesktopIcon({ tone, children }: { tone: string; children: ReactNode }) {
  return (
    <span className={clsx('grid size-6 place-items-center rounded-md text-white', tone)}>
      {children}
    </span>
  )
}

/** Mobile upcoming cheques (code.html): party name, days chip, emoji avatar, amount. */
function UpcomingChecksMobile({
  dashboard,
  view,
}: {
  dashboard: ReturnType<typeof useDashboard>
  view: DashboardView | null
}) {
  return (
    <section
      aria-label="چک‌های سررسید نزدیک"
      className="my-0.5 rounded-xl border border-slate-100 bg-white p-2.5 shadow-soft md:hidden"
    >
      <div className="flex items-center justify-between border-b border-slate-50 pb-1.5">
        <h3 className="flex items-center gap-1 text-xs font-extrabold text-ink-800">
          چک‌های سررسید نزدیک
        </h3>
        <Link
          to="/cheques"
          className="text-[11px] font-semibold text-primary-600 hover:text-primary-700"
        >
          مشاهده همه
        </Link>
      </div>
      {dashboard.isPending ? (
        <div className="pt-2">
          <Spinner />
        </div>
      ) : view && view.upcoming_cheques.length > 0 ? (
        <div className="mt-1.5 space-y-1.5">
          {view.upcoming_cheques.slice(0, 3).map((item, i) => {
            const days = Math.max(item.days_until, 0)
            const tone =
              days <= 3
                ? 'text-expense-500'
                : days <= 7
                  ? 'text-amber-600'
                  : 'text-orange-500'
            const chip =
              days <= 3
                ? 'bg-rose-50 text-rose-600'
                : days <= 7
                  ? 'bg-amber-50 text-amber-600'
                  : 'bg-emerald-50 text-primary-600'
            return (
              <div key={item.cheque.id}>
                {i > 0 ? <div className="h-px bg-slate-50" /> : null}
                <div className="flex items-center justify-between py-0.5">
                  <div className="text-right">
                    <p className="text-[12px] font-bold leading-tight text-ink-800">
                      {item.cheque.bank_name}
                    </p>
                    <p className={clsx('mt-0.5 flex items-center gap-1 text-[10px]', tone)}>
                      <Clock className="size-3" aria-hidden />
                      {toPersianDigits(String(days))} روز تا سررسید
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span
                      className={clsx(
                        'rounded-full px-1.5 py-0.5 text-[10px] font-medium',
                        chip,
                      )}
                    >
                      {toPersianDigits(String(days))} روز قبل
                    </span>
                    <span className="text-[11px] font-bold text-ink-700">
                      <Money rial={item.cheque.amount_rial} showUnit={false} />
                    </span>
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <p className="pt-2 text-center text-[11px] text-ink-400">چک نزدیکی ثبت نشده است.</p>
      )}
    </section>
  )
}

/** Mobile debt summary (code.html): color dot + name + amount + «n روز قبل» chip. */
function DebtsSummaryMobile({ view }: { view: DashboardView | null }) {
  return (
    <section
      aria-label="خلاصه بدهی‌ها"
      className="mt-0.5 mb-4 rounded-xl border border-slate-100 bg-white p-2.5 shadow-soft md:hidden"
    >
      <div className="flex items-center justify-between border-b border-slate-50 pb-1.5">
        <h3 className="text-xs font-extrabold text-ink-800">خلاصه بدهی‌ها</h3>
        <Link
          to="/debts"
          className="text-[11px] font-semibold text-primary-600 hover:text-primary-700"
        >
          مشاهده همه
        </Link>
      </div>
      {view && view.debts.length > 0 ? (
        <div className="mt-1.5 space-y-1.5">
          {view.debts.slice(0, 3).map((debt, i) => (
            <div key={debt.id}>
              {i > 0 ? <div className="h-px bg-slate-50" /> : null}
              <div className="flex items-center justify-between py-0.5 text-xs">
                <div className="flex items-center gap-1 text-[11px] font-bold text-ink-800">
                  <span className={clsx('size-1.5 rounded-full', debtDot(debt.status))} aria-hidden />
                  <span>{debt.description?.trim() || DEBT_DIRECTION_LABELS[debt.direction]}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="text-[11px] font-semibold text-ink-700">
                    <Money rial={debt.remaining_rial} showUnit={false} /> تومان
                  </span>
                  <span
                    className={clsx(
                      'rounded-full px-1.5 py-0.5 text-[9px] font-medium',
                      debtTone(debt.status),
                    )}
                  >
                    {dueLabel(debt)}
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <p className="pt-2 text-center text-[11px] text-ink-400">بدهی ثبت نشده است.</p>
      )}
    </section>
  )
}

// --------------------------------------------------------------------- pieces

function CardHeader({ title, to }: { title: string; to: string }) {
  return (
    <div className="mb-3 flex items-center justify-between border-b border-slate-100 pb-3">
      <h2 className="text-xs font-bold text-ink-800">{title}</h2>
      <Link to={to} className="text-[11px] font-semibold text-primary-600 hover:underline">
        مشاهده همه
      </Link>
    </div>
  )
}

function SummaryCard({
  label,
  amount,
  amountClass,
  cardClass,
  icon,
  className,
}: {
  label: string
  amount: ReactNode
  amountClass: string
  cardClass: string
  icon: ReactNode
  className?: string
}) {
  return (
    <div
      className={clsx(
        'flex flex-col justify-between rounded-xl border p-2 shadow-soft md:rounded-2xl md:p-4',
        cardClass,
        className,
      )}
    >
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-medium text-ink-500 md:text-xs">{label}</span>
        {icon}
      </div>
      <div className="mt-1 md:mt-4">
        <span
          className={clsx(
            'text-sm font-bold leading-none tracking-tight md:text-base md:leading-tight',
            amountClass,
          )}
        >
          {amount}
        </span>
        <span className="mt-0.5 block text-[9px] font-medium text-ink-400 md:mt-0 md:inline md:text-[11px] md:text-ink-500">
          تومان
        </span>
      </div>
    </div>
  )
}

function dueLabel(debt: DebtView): string {
  if (!debt.due_date) return 'بدون سررسید'
  const days = daysUntil(debt.due_date)
  if (days < 0) return `${toPersianDigits(String(Math.abs(days)))} روز قبل`
  return `${toPersianDigits(String(days))} روز تا سررسید`
}

function daysUntil(dateStr: string): number {
  const due = new Date(`${dateStr}T00:00:00`)
  const today = new Date()
  return Math.round((due.getTime() - today.getTime()) / 86_400_000)
}

function debtTone(status: DebtView['status']): string {
  switch (status) {
    case 'open':
      return 'bg-rose-50 text-rose-500'
    case 'partial':
      return 'bg-amber-50 text-amber-600'
    case 'settled':
      return 'bg-emerald-50 text-primary-600'
    default:
      return 'bg-slate-100 text-ink-500'
  }
}

function debtDot(status: DebtView['status']): string {
  switch (status) {
    case 'open':
      return 'bg-rose-400'
    case 'partial':
      return 'bg-amber-400'
    case 'settled':
      return 'bg-emerald-400'
    default:
      return 'bg-slate-300'
  }
}

// --------------------------------------------------------------------- helpers

function toChartPoint(p: {
  jalali_year: number
  jalali_month: number
  income_rial: number
  expense_rial: number
}) {
  return {
    label: JALALI_MONTH_NAMES[p.jalali_month - 1] ?? String(p.jalali_month),
    income: p.income_rial,
    expense: p.expense_rial,
  }
}

function isDashboardView(value: unknown): value is DashboardView {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as DashboardView).total_balance_rial === 'number' &&
    Array.isArray((value as DashboardView).upcoming_cheques) &&
    Array.isArray((value as DashboardView).recent_transactions) &&
    Array.isArray((value as DashboardView).debts)
  )
}

function SignedMoney({ rial, kind }: { rial: number; kind: string }) {
  const value = rialFromApi(rial)
  const sign = kind === 'expense' ? '- ' : '+ '
  const cls = kind === 'expense' ? 'text-expense-500' : 'text-primary-500'
  return (
    <span className={clsx('text-xs font-bold tabular-nums', cls)} dir="ltr">
      {sign}
      {formatToman(value)}
    </span>
  )
}

export type { UpcomingChequeView }
