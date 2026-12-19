/**
 * FR-09 (v0.7.2.5): the "due day" dialog. When the app opens and there are
 * payables whose due date has arrived (pending issued cheques / open payable
 * debts — GET /due-today), ask about them one by one:
 *
 *   «پرداخت شد»  → clear the cheque (money leaves the chosen account) or
 *                  settle the debt from the account.
 *   «پرداخت نشد» → bounce the cheque (it joins the برگشتی filter) and post a
 *                  warning notification toast. For a debt nothing changes
 *                  (it simply stays open until settled).
 *
 * Money only moves on the user's explicit answer — nothing is automatic.
 */

import { useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, BadgeCheck, X } from 'lucide-react'
import {
  useAccounts,
  useBounceCheque,
  useClearCheque,
  useDueToday,
  useParties,
  useSettleDebt,
  type DueTodayItem,
} from '@/api/resources'
import { useToast } from '@/components/ui/useToast'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { Money } from '@/components/ui/Money'
import { SelectField } from '@/components/ui/SelectField'
import { ApiError } from '@/api/client'
import { isoToJalali } from '@/lib/jalali'
import { toPersianDigits } from '@/lib/format'

/** The same dialog reappears on next app open if the user skips an item. */
const DISMISSED_KEY = 'dueTodayDismissedAt'

/** Read the stored dismissal date (private mode → null, dialog shows). */
function readDismissed(): string | null {
  try {
    return localStorage.getItem(DISMISSED_KEY)
  } catch {
    return null
  }
}

export function DueTodayDialog() {
  const due = useDueToday()
  const toast = useToast()
  const qc = useQueryClient()
  const [index, setIndex] = useState(0)
  const [accountId, setAccountId] = useState('')
  // One dismissal per day: skipping the dialog today must not nag on every
  // navigation — only on the next app open (next calendar day).
  const [dismissedToday, setDismissedToday] = useState<string | null>(readDismissed)

  const todayIso = new Date().toISOString().slice(0, 10)
  const items = useMemo(
    () => (due.data?.items ?? []).filter((i) => i.due_date !== null),
    [due.data],
  )
  const item: DueTodayItem | undefined = items.length > index ? items[index] : undefined
  const accounts = useAccounts()
  const parties = useParties()

  const clear = useClearCheque()
  const bounce = useBounceCheque()
  const settle = useSettleDebt()

  // Derived default account: the first one until the user picks another —
  // no effect needed, the select simply shows the fallback.
  const effectiveAccountId = accountId || accounts.data?.[0]?.id || ''

  const partyName = (id: string) =>
    (parties.data ?? []).find((p) => p.id === id)?.name ?? 'طرف حساب'

  const jalali = (iso: string) => {
    const parts = isoToJalali(iso)
    return parts
      ? toPersianDigits(
          `${parts[0]}/${String(parts[1]).padStart(2, '0')}/${String(parts[2]).padStart(2, '0')}`,
        )
      : iso
  }

  const invalidateAll = () => {
    qc.invalidateQueries({ queryKey: ['due-today'] })
    qc.invalidateQueries({ queryKey: ['notifications'] })
  }

  const onPaid = async () => {
    if (!item || !effectiveAccountId) return
    try {
      if (item.source === 'cheque') {
        await clear.mutateAsync({ cheque_id: item.id, account_id: effectiveAccountId })
        toast('چک وصول شد و مبلغ از حساب کم شد.')
      } else {
        await settle.mutateAsync({
          debt_id: item.id,
          account_id: effectiveAccountId,
          amount_rial: BigInt(item.amount_rial),
        })
        toast('بدهی تسویه شد و مبلغ از حساب کم شد.')
      }
      invalidateAll()
      setIndex((i) => i + 1)
    } catch (e) {
      toast(e instanceof ApiError ? e.message : 'ثبت پرداخت ناموفق بود.', 'error')
    }
  }

  const onNotPaid = async () => {
    if (!item) return
    if (item.source === 'cheque') {
      try {
        await bounce.mutateAsync(item.id)
        toast('چک به وضعیت برگشتی رفت.', 'error')
        invalidateAll()
      } catch (e) {
        toast(e instanceof ApiError ? e.message : 'ثبت برگشتی ناموفق بود.', 'error')
        return
      }
    } else {
      toast('بدهی باز می‌ماند تا تسویه کنید.', 'info')
    }
    setIndex((i) => i + 1)
  }

  const onSkip = () => {
    try {
      localStorage.setItem(DISMISSED_KEY, todayIso)
    } catch {
      /* ignore */
    }
    setDismissedToday(todayIso)
  }

  const open =
    !due.isPending &&
    !due.isError &&
    item !== undefined &&
    dismissedToday !== todayIso &&
    (accounts.data?.length ?? 0) > 0

  if (!item) return null

  const overdue = item.due_date! < todayIso

  return (
    <Modal
      open={open}
      onClose={onSkip}
      title={overdue ? 'سررسید گذشته' : 'روز سررسید است'}
      dismissible={false}
    >
      <div className="space-y-4">
        <div className="flex items-start gap-3 rounded-xl bg-amber-50 p-3">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-amber-500" aria-hidden />
          <div className="min-w-0">
            <p className="text-sm font-bold text-ink-900">
              {item.source === 'cheque'
                ? `چک ${item.bank_name || ''} — ${partyName(item.party_id)}`
                : `بدهی ${partyName(item.party_id)}`}
            </p>
            <p className="mt-1 text-xs text-ink-500">
              {overdue
                ? `سررسید ${jalali(item.due_date!)} بوده و گذشته است.`
                : `امروز (${jalali(item.due_date!)}) سررسید این مورد است.`}{' '}
              آیا پرداخت کرده‌اید؟
            </p>
            <p className="mt-1 text-sm font-extrabold text-ink-900">
              <Money rial={item.amount_rial} />
            </p>
          </div>
        </div>

        {item.source === 'cheque' && (
          <div>
            <p className="mb-1 text-xs font-bold text-ink-700">
              در صورت پرداخت، از کدام حساب کسر شود؟
            </p>
            <SelectField
              aria-label="حساب پرداخت"
              options={(accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))}
              value={effectiveAccountId}
              onChange={(e) => setAccountId(e.target.value)}
            />
          </div>
        )}
        {item.source === 'debt' && (
          <div>
            <p className="mb-1 text-xs font-bold text-ink-700">
              در صورت پرداخت، از کدام حساب کسر شود؟
            </p>
            <SelectField
              aria-label="حساب پرداخت"
              options={(accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))}
              value={effectiveAccountId}
              onChange={(e) => setAccountId(e.target.value)}
            />
          </div>
        )}

        <div className="flex flex-col gap-2 sm:flex-row">
          <Button
            type="button"
            className="flex-1"
            onClick={() => void onPaid()}
            loading={clear.isPending || settle.isPending}
            disabled={!effectiveAccountId}
          >
            <BadgeCheck className="size-4" aria-hidden />
            پرداخت شد
          </Button>
          <Button
            type="button"
            variant="secondary"
            className="flex-1"
            onClick={() => void onNotPaid()}
            loading={bounce.isPending}
          >
            پرداخت نشد
          </Button>
          <Button type="button" variant="ghost" onClick={onSkip} aria-label="بعداً یادم بیاور">
            <X className="size-4" aria-hidden />
            بعداً
          </Button>
        </div>

        {items.length > 1 && (
          <p className="text-center text-[11px] text-ink-400">
            مورد {toPersianDigits(String(index + 1))} از {toPersianDigits(String(items.length))}
          </p>
        )}
      </div>
    </Modal>
  )
}
