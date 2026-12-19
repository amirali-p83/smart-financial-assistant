/**
 * Global search (TopBar). One query box → live results across the three
 * things a shop owner actually searches: transactions (by description/party —
 * the API's `q` filter), parties (client-side name filter) and cheques
 * (bank/party/number, client-side). Enter or a result click navigates.
 *
 * The transactions search runs server-side (debounced); parties/cheques are
 * already fully loaded lists, so they're filtered locally.
 */

import { useEffect, useMemo, useRef, useState } from 'react'
import { Bell, CalendarDays, FileBadge, HandCoins, Search, UserRound, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '@/auth/useAuth'
import { useUnreadCount } from '@/api/reminders'
import { useCheques, useParties, useTransactions } from '@/api/resources'
import { Money } from '@/components/ui/Money'
import { Skeleton } from '@/components/ui/primitives'
import { formatJalaliLong, toPersianDigits } from '@/lib/format'
import { useNow } from '@/lib/useNow'

/** Debounced value hook (header search, 350ms). */
function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(t)
  }, [value, delayMs])
  return debounced
}

export function TopBar() {
  const now = useNow()
  const { user } = useAuth()
  const { data: unread } = useUnreadCount()
  const count = unread?.unread ?? 0
  const name = user?.full_name?.trim() || 'کاربر'
  const role = user?.business_name?.trim() || 'صاحب کسب‌وکار'
  return (
    <header className="hidden items-center justify-between gap-4 pb-4 pt-6 md:flex">
      {/* Date indicator */}
      <time
        dateTime={now.toISOString()}
        className="flex items-center gap-2 text-xs font-medium text-ink-500"
      >
        <CalendarDays className="size-4 text-ink-400" aria-hidden="true" />
        {formatJalaliLong(now)}
      </time>

      {/* Search, notifications and profile */}
      <div className="flex items-center gap-4">
        <GlobalSearch />

        <Link
          to="/reminders"
          aria-label={count > 0 ? `اعلان‌ها (${count} خوانده‌نشده)` : 'اعلان‌ها'}
          className="relative rounded-full border border-slate-200/80 bg-white p-2 text-ink-700 transition-colors hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-primary-500"
        >
          {count > 0 && (
            <span
              className="absolute -end-1 -top-1 grid min-w-4 place-items-center rounded-full bg-expense-500 px-1 text-[10px] font-bold leading-4 text-white"
              aria-hidden="true"
            >
              {toPersianDigits(String(count))}
            </span>
          )}
          <Bell className="size-4" aria-hidden="true" />
        </Link>

        <div className="flex items-center gap-2">
          <span className="grid size-9 shrink-0 place-items-center rounded-full border border-slate-200 bg-primary-100 text-primary-600">
            <UserRound className="size-5" aria-hidden="true" />
          </span>
          <div className="text-end leading-tight">
            <p className="text-xs font-bold text-ink-800">{name}</p>
            <p className="text-[10px] text-ink-400">{role}</p>
          </div>
        </div>
      </div>
    </header>
  )
}

function GlobalSearch() {
  const [term, setTerm] = useState('')
  const [open, setOpen] = useState(false)
  const debounced = useDebounced(term.trim(), 350)
  const boxRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  const hasQuery = debounced.length >= 2

  // Transactions are searched server-side (q filter over description/party).
  const txns = useTransactions(hasQuery ? { q: debounced, page_size: 5 } : {})
  const parties = useParties()
  const cheques = useCheques({})

  // Close on outside click / Escape.
  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [])

  const partyHits = useMemo(() => {
    if (!hasQuery) return []
    const q = debounced.toLowerCase()
    return (parties.data ?? []).filter((p) => p.name.toLowerCase().includes(q)).slice(0, 4)
  }, [parties.data, debounced, hasQuery])

  const chequeHits = useMemo(() => {
    if (!hasQuery) return []
    const q = debounced.toLowerCase()
    return (cheques.data ?? [])
      .filter(
        (c) =>
          c.bank_name?.toLowerCase().includes(q) ||
          c.cheque_number?.toLowerCase().includes(q) ||
          c.description?.toLowerCase().includes(q),
      )
      .slice(0, 4)
  }, [cheques.data, debounced, hasQuery])

  const showResults = open && hasQuery
  const totalHits =
    (txns.data?.length ?? 0) + partyHits.length + chequeHits.length

  return (
    <div ref={boxRef} className="relative w-80 max-w-[40vw]">
      <label className="relative block">
        <span className="sr-only">جستجو</span>
        <Search
          className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-ink-400"
          aria-hidden="true"
        />
        <input
          type="search"
          value={term}
          onChange={(e) => {
            setTerm(e.target.value)
            setOpen(true)
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && term.trim()) {
              navigate(`/transactions?q=${encodeURIComponent(term.trim())}`)
              setOpen(false)
            }
          }}
          placeholder="جستجو در تراکنش‌ها، اشخاص، چک‌ها..."
          className="w-full rounded-full border border-slate-200/80 bg-white py-2 pe-4 ps-9 text-xs text-ink-700 placeholder:text-ink-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
        />
      </label>

      {showResults && (
        <div className="absolute end-0 top-[calc(100%+0.5rem)] z-40 w-96 max-w-[80vw] overflow-hidden rounded-2xl border border-surface-line bg-white shadow-card">
          <div className="flex items-center justify-between border-b border-slate-50 px-3 py-2">
            <p className="text-xs font-bold text-ink-700">
              نتایج برای «{term.trim()}»
              {totalHits > 0 ? ` (${toPersianDigits(String(totalHits))})` : ''}
            </p>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="بستن نتایج"
              className="rounded-full p-1 text-ink-400 hover:bg-slate-50"
            >
              <X className="size-3.5" aria-hidden />
            </button>
          </div>

          <div className="max-h-80 overflow-y-auto">
            {txns.isPending && <div className="p-3"><Skeleton className="h-12" /></div>}

            {txns.data && txns.data.length > 0 && (
              <Section title="تراکنش‌ها" icon={<HandCoins className="size-3.5" aria-hidden />}>
                {txns.data.map((t) => (
                  <ResultRow
                    key={t.id}
                    to={`/transactions?q=${encodeURIComponent(debounced)}`}
                    title={t.description?.trim() || (t.kind === 'income' ? 'درآمد' : 'هزینه')}
                    sub={t.occurred_on_jalali}
                    amount={<Money rial={t.amount_rial} showUnit={false} />}
                    onNavigate={() => setOpen(false)}
                  />
                ))}
              </Section>
            )}

            {partyHits.length > 0 && (
              <Section title="اشخاص" icon={<UserRound className="size-3.5" aria-hidden />}>
                {partyHits.map((p) => (
                  <ResultRow
                    key={p.id}
                    to="/debts"
                    title={p.name}
                    sub="طرف حساب"
                    onNavigate={() => setOpen(false)}
                  />
                ))}
              </Section>
            )}

            {chequeHits.length > 0 && (
              <Section title="چک‌ها" icon={<FileBadge className="size-3.5" aria-hidden />}>
                {chequeHits.map((c) => (
                  <ResultRow
                    key={c.id}
                    to="/cheques"
                    title={c.bank_name || 'چک'}
                    sub={`سررسید ${c.due_date}`}
                    amount={<Money rial={c.amount_rial} showUnit={false} />}
                    onNavigate={() => setOpen(false)}
                  />
                ))}
              </Section>
            )}

            {!txns.isPending && totalHits === 0 && (
              <p className="p-4 text-center text-xs text-ink-400">
                نتیجه‌ای پیدا نشد؛ عبارت دیگری امتحان کنید.
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function Section({
  title,
  icon,
  children,
}: {
  title: string
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div>
      <p className="flex items-center gap-1.5 bg-surface-bg px-3 py-1.5 text-[10px] font-bold text-ink-500">
        {icon}
        {title}
      </p>
      {children}
    </div>
  )
}

function ResultRow({
  to,
  title,
  sub,
  amount,
  onNavigate,
}: {
  to: string
  title: string
  sub: string
  amount?: React.ReactNode
  onNavigate?: () => void
}) {
  return (
    <Link
      to={to}
      onClick={onNavigate}
      className="flex items-center justify-between gap-2 px-3 py-2 text-xs transition-colors hover:bg-primary-50/50"
    >
      <div className="min-w-0">
        <p className="truncate font-bold text-ink-800">{title}</p>
        <p className="text-[10px] text-ink-400">{sub}</p>
      </div>
      {amount ? <span className="shrink-0 font-bold text-ink-700 text-[11px]">{amount}</span> : null}
    </Link>
  )
}
