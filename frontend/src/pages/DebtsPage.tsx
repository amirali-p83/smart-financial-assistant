/**
 * Debts & receivables page. Lists open/partial debts with direction filter and
 * a create modal.
 *
 * Registering a debt/receivable mirrors the cheque flow: only the direction,
 * the party NAME, and the amount are required. The party is resolved from the
 * typed name (find-or-create via useResolveParty). The due date is optional;
 * when blank, no due date is sent (the API accepts null). The API-required
 * `issued_on` defaults to today, and `origin`/`recognize_in_pnl` are set
 * automatically from the direction so the user never sees them.
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { z } from 'zod'
import { useToast } from '@/components/ui/useToast'
import { AmountInput } from '@/components/ui/AmountInput'
import { Button } from '@/components/ui/Button'
import { DateField } from '@/components/ui/DateField'
import { Field } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Money } from '@/components/ui/Money'
import { PageHeader } from '@/components/ui/PageHeader'
import { SegmentedControl, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import { TextField } from '@/components/ui/TextField'
import {
  useCreateDebt,
  useDebts,
  useParties,
  useResolveParty,
  type DebtDirection,
} from '@/api/resources'
import { DEBT_DIRECTION_LABELS, DEBT_STATUS_LABELS } from '@/lib/labels'
import { ApiError } from '@/api/client'

const schema = z.object({
  direction: z.enum(['payable', 'receivable']),
  amount_rial: z.custom<bigint>((v) => typeof v === 'bigint' && v > 0n, 'مبلغ را درست وارد کنید.'),
  party_name: z.string().trim().min(1, 'نام شخص را وارد کنید.').max(120),
  due_date: z.string().optional(),
  description: z.string().trim().max(280).optional(),
})
type DebtValues = z.infer<typeof schema>

const DIRECTION_OPTIONS = [
  { value: '' as const, label: 'همه' },
  { value: 'payable' as const, label: 'بدهی' },
  { value: 'receivable' as const, label: 'مطالبات' },
]
const FORM_DIRECTION_OPTIONS = [
  { value: 'payable' as const, label: 'بدهی' },
  { value: 'receivable' as const, label: 'مطالبات' },
]

/** The API requires `issued_on`; when the user skips it we use today. */
function todayIso(): string {
  return new Date().toISOString().slice(0, 10)
}

export function DebtsPage() {
  const [open, setOpen] = useState(false)
  const [direction, setDirection] = useState<DebtDirection | ''>('')
  const list = useDebts({ direction: direction || undefined })
  const toast = useToast()
  const parties = useParties()
  const resolveParty = useResolveParty()

  const create = useCreateDebt()
  const form = useForm<DebtValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      direction: 'payable',
      amount_rial: 0n,
      party_name: '',
      due_date: '',
      description: '',
    },
  })

  const onSubmit = async (values: DebtValues) => {
    try {
      const party_id = await resolveParty(values.party_name)
      await create.mutateAsync({
        party_id,
        direction: values.direction,
        amount_rial: values.amount_rial,
        // issued_on is API-required; the user's due date is the optional one.
        issued_on: todayIso(),
        // Auto-derive origin from direction so the user doesn't choose it.
        origin: values.direction === 'payable' ? 'credit_purchase' : 'credit_sale',
        // Don't touch P&L (would force a category the user didn't pick).
        recognize_in_pnl: false,
        due_date: values.due_date || undefined,
        description: values.description?.trim() || values.party_name.trim(),
      })
      toast('بدهی/مطالبات ثبت شد.')
      form.reset()
      setOpen(false)
    } catch (error) {
      toast(error instanceof ApiError ? error.message : 'ثبت ناموفق بود.', 'error')
    }
  }

  const partyNameOf = (id: string) =>
    (parties.data ?? []).find((p) => p.id === id)?.name ?? ''

  return (
    <div>
      <PageHeader
        title="بدهی‌ها و مطالبات"
        description="وام‌ها، خرید و فروش اعتباری و تسویه‌ها."
        actionLabel="ثبت جدید"
        onAction={() => setOpen(true)}
      />

      <div className="mb-3">
        <SegmentedControl
          ariaLabel="جهت"
          options={DIRECTION_OPTIONS}
          value={direction}
          onChange={setDirection}
        />
      </div>

      {list.isPending ? (
        <Skeleton className="h-40" />
      ) : list.isError ? (
        <ErrorState message="بارگذاری ناموفق بود." onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <EmptyState title="موردی ثبت نشده" message="بدهی یا مطالبات جدید را اضافه کنید." />
      ) : (
        <section className="overflow-hidden rounded-card bg-white shadow-card">
          <ul className="divide-y divide-surface-line">
            {list.data.map((d) => {
              const name = partyNameOf(d.party_id) || d.description?.trim()
              return (
                <li
                  key={d.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-bold">{name || DEBT_DIRECTION_LABELS[d.direction]}</p>
                    <p className="text-xs text-ink-500">
                      {DEBT_DIRECTION_LABELS[d.direction]} · {DEBT_STATUS_LABELS[d.status]}
                      {d.due_date ? ` · سررسید ${d.due_date}` : ''}
                    </p>
                  </div>
                  <span className="text-sm font-bold tabular-nums">
                    <Money rial={d.remaining_rial} />
                  </span>
                </li>
              )
            })}
          </ul>
        </section>
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="ثبت بدهی/مطالبات">
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <Controller
            control={form.control}
            name="direction"
            render={({ field }) => (
              <Field label="جهت" required>
                <SegmentedControl
                  ariaLabel="جهت"
                  options={FORM_DIRECTION_OPTIONS}
                  value={field.value}
                  onChange={field.onChange}
                />
              </Field>
            )}
          />
          <Field label="نام شخص" required error={form.formState.errors.party_name?.message}>
            <TextField
              placeholder="مثلاً علی رضایی"
              autoComplete="off"
              {...form.register('party_name')}
            />
          </Field>
          <Field label="مبلغ" required error={form.formState.errors.amount_rial?.message}>
            <Controller
              control={form.control}
              name="amount_rial"
              render={({ field }) => (
                <AmountInput value={field.value} onChange={field.onChange} unit="toman" />
              )}
            />
          </Field>
          <Controller
            control={form.control}
            name="due_date"
            render={({ field, fieldState }) => (
              <DateField
                label="تاریخ سررسید"
                hint="اختیاری"
                value={field.value ?? null}
                onChange={field.onChange}
                error={fieldState.error?.message}
              />
            )}
          />
          <Field label="توضیحات" error={form.formState.errors.description?.message}>
            <TextField {...form.register('description')} />
          </Field>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              className="flex-1"
              onClick={() => setOpen(false)}
            >
              انصراف
            </Button>
            <Button type="submit" loading={create.isPending} className="flex-1">
              ثبت
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
