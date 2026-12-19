/**
 * Cheques page (docs/09). Lists cheques with direction/status filters and a
 * create modal.
 *
 * Registering a cheque is intentionally minimal — per the product brief, the
 * user only needs to enter the amount, the due date, and the party NAME. No
 * pre-registered party is required: useResolveParty finds or creates the party
 * from the typed name. Bank name and cheque number are optional (tucked under
 * "جزئیات بیشتر") and default to a sentinel/auto value when left blank, so the
 * API contract (which requires them) is still satisfied.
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
import { SegmentedControl } from '@/components/ui/primitives'
import { TextField } from '@/components/ui/TextField'
import { Badge, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import {
  useCheques,
  useCreateCheque,
  useParties,
  useResolveParty,
  type ChequeDirection,
  type ChequeView,
} from '@/api/resources'
import { CHEQUE_DIRECTION_LABELS, CHEQUE_STATUS_LABELS, CHEQUE_STATUS_TONE } from '@/lib/labels'
import { ApiError } from '@/api/client'

const schema = z.object({
  direction: z.enum(['received', 'issued']),
  amount_rial: z.custom<bigint>((v) => typeof v === 'bigint' && v > 0n, 'مبلغ را درست وارد کنید.'),
  party_name: z.string().trim().min(1, 'نام شخص را وارد کنید.').max(120),
  due_date: z.string().min(1, 'تاریخ سررسید را انتخاب کنید.'),
  bank_name: z.string().trim().max(120).optional(),
  cheque_number: z.string().trim().max(64).optional(),
  description: z.string().trim().max(280).optional(),
})
type ChequeValues = z.infer<typeof schema>

const DIRECTION_OPTIONS = [
  { value: 'received' as const, label: 'دریافتی' },
  { value: 'issued' as const, label: 'صادره' },
]

/** Auto-generated cheque number when the user doesn't fill the optional field.
 * Hoisted to module scope so the react-hooks/purity rule doesn't flag Date.now()
 * inside the component body. */
function autoChequeNumber(): string {
  return `CHQ-${Date.now()}`
}

export function ChequesPage() {
  const [open, setOpen] = useState(false)
  const [direction, setDirection] = useState<ChequeDirection | ''>('')
  const cheques = useCheques({
    direction: direction || undefined,
  })
  const toast = useToast()
  const parties = useParties()
  const resolveParty = useResolveParty()

  const create = useCreateCheque()
  const form = useForm<ChequeValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      direction: 'received',
      amount_rial: 0n,
      party_name: '',
      due_date: '',
      bank_name: '',
      cheque_number: '',
      description: '',
    },
  })

  const onSubmit = async (values: ChequeValues) => {
    try {
      const party_id = await resolveParty(values.party_name)
      // The API requires bank_name and cheque_number; default to a sentinel /
      // an auto code when the user skipped the optional "جزئیات بیشتر" fields.
      const bankName = values.bank_name?.trim() || 'نامشخص'
      const chequeNumber = values.cheque_number?.trim() || autoChequeNumber()
      await create.mutateAsync({
        direction: values.direction,
        amount_rial: values.amount_rial,
        bank_name: bankName,
        cheque_number: chequeNumber,
        due_date: values.due_date,
        party_id,
        description: values.description?.trim() || undefined,
      })
      toast('چک ثبت شد.')
      form.reset()
      setOpen(false)
    } catch (error) {
      toast(error instanceof ApiError ? error.message : 'ثبت چک ناموفق بود.', 'error')
    }
  }

  return (
    <div>
      <PageHeader
        title="چک‌ها"
        description="مدیریت چک‌های دریافتی و صادره و سررسید آن‌ها."
        actionLabel="ثبت چک جدید"
        onAction={() => setOpen(true)}
      />

      <div className="mb-3 flex flex-wrap gap-2">
        <SegmentedControl
          ariaLabel="جهت چک"
          options={[
            { value: '' as const, label: 'همه' },
            { value: 'received' as const, label: 'دریافتی' },
            { value: 'issued' as const, label: 'صادره' },
          ]}
          value={direction}
          onChange={setDirection}
        />
      </div>

      {cheques.isPending ? (
        <Skeleton className="h-40" />
      ) : cheques.isError ? (
        <ErrorState message="بارگذاری چک‌ها ناموفق بود." onRetry={() => void cheques.refetch()} />
      ) : cheques.data.length === 0 ? (
        <EmptyState title="چکی ثبت نشده" message="با دکمهٔ «ثبت چک جدید» اولین چک را اضافه کنید." />
      ) : (
        <ChequeList rows={cheques.data} partyNameOf={partyNameOf(parties.data ?? [])} />
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="ثبت چک">
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <Controller
            control={form.control}
            name="direction"
            render={({ field }) => (
              <Field label="جهت" required>
                <SegmentedControl
                  ariaLabel="جهت چک"
                  options={DIRECTION_OPTIONS}
                  value={field.value}
                  onChange={field.onChange}
                />
              </Field>
            )}
          />
          <Field label="مبلغ" required error={form.formState.errors.amount_rial?.message}>
            <Controller
              control={form.control}
              name="amount_rial"
              render={({ field }) => (
                <AmountInput value={field.value} onChange={field.onChange} unit="toman" />
              )}
            />
          </Field>
          <Field label="نام شخص" required error={form.formState.errors.party_name?.message}>
            <TextField
              placeholder="مثلاً علی رضایی"
              autoComplete="off"
              {...form.register('party_name')}
            />
          </Field>
          <Controller
            control={form.control}
            name="due_date"
            render={({ field, fieldState }) => (
              <DateField
                label="تاریخ سررسید"
                required
                value={field.value}
                onChange={field.onChange}
                error={fieldState.error?.message}
              />
            )}
          />
          <details className="rounded-control border border-surface-line bg-white px-3 py-2 text-sm">
            <summary className="cursor-pointer font-bold text-ink-700">جزئیات بیشتر (اختیاری)</summary>
            <div className="mt-3 grid gap-4 sm:grid-cols-2">
              <Field label="بانک" error={form.formState.errors.bank_name?.message}>
                <TextField placeholder="مثلاً ملی" {...form.register('bank_name')} />
              </Field>
              <Field label="شماره چک" error={form.formState.errors.cheque_number?.message}>
                <TextField dir="ltr" placeholder="۱۲۳۴۵۶۷" {...form.register('cheque_number')} />
              </Field>
            </div>
            <Field label="توضیحات" error={form.formState.errors.description?.message}>
              <TextField {...form.register('description')} />
            </Field>
          </details>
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
              ثبت چک
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

function partyNameOf(parties: { id: string; name: string }[]) {
  return (id: string) => parties.find((p) => p.id === id)?.name ?? ''
}

function ChequeList({
  rows,
  partyNameOf,
}: {
  rows: ChequeView[]
  partyNameOf: (id: string) => string
}) {
  return (
    <section className="overflow-hidden rounded-card bg-white shadow-card">
      <ul className="divide-y divide-surface-line">
        {rows.map((c) => {
          const party = partyNameOf(c.party_id)
          const bank = c.bank_name && c.bank_name !== 'نامشخص' ? c.bank_name : null
          return (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <div className="min-w-0">
                <p className="truncate text-sm font-bold">
                  {party || CHEQUE_DIRECTION_LABELS[c.direction]}
                  {bank ? ` — ${bank}` : ''}
                </p>
                <p className="text-xs text-ink-500">
                  {CHEQUE_DIRECTION_LABELS[c.direction]} · سررسید {c.due_date}
                  {c.cheque_number && !c.cheque_number.startsWith('CHQ-')
                    ? ` · شماره ${c.cheque_number}`
                    : ''}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={CHEQUE_STATUS_TONE[c.status]}>{CHEQUE_STATUS_LABELS[c.status]}</Badge>
                <span className="text-sm font-bold tabular-nums">
                  <Money rial={c.amount_rial} />
                </span>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
