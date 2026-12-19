/**
 * Transactions page. Lists income/expense/transfer rows with a kind filter and a
 * create modal. Create sends an Idempotency-Key (the hook attaches one).
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { Controller, useForm, useWatch } from 'react-hook-form'
import { useSearchParams } from 'react-router-dom'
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
import { SelectField } from '@/components/ui/SelectField'
import { TextField } from '@/components/ui/TextField'
import { Badge, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import {
  useAccounts,
  useCategories,
  useCreateTransaction,
  useParties,
  useTransactions,
  type TransactionKind,
} from '@/api/resources'
import { TRANSACTION_KIND_LABELS } from '@/lib/labels'
import { ApiError } from '@/api/client'

const schema = z.object({
  kind: z.enum(['income', 'expense']),
  amount_rial: z.custom<bigint>((v) => typeof v === 'bigint' && v > 0n, 'مبلغ را درست وارد کنید.'),
  occurred_on: z.string().min(1, 'تاریخ را انتخاب کنید.'),
  account_id: z.string().min(1, 'حساب را انتخاب کنید.'),
  category_id: z.string().min(1, 'دسته‌بندی را انتخاب کنید.'),
  party_id: z.string().optional(),
  description: z.string().trim().max(280).optional(),
})
type TxValues = z.infer<typeof schema>

const KIND_OPTIONS = [
  { value: '' as const, label: 'همه' },
  { value: 'income' as const, label: 'درآمد' },
  { value: 'expense' as const, label: 'هزینه' },
]

export function TransactionsPage() {
  const [open, setOpen] = useState(false)
  const [kind, setKind] = useState<TransactionKind | ''>('')
  // The header search navigates here with ?q=…; it feeds the same server-side
  // filter the dropdown uses, so Enter and the dropdown agree.
  const [searchParams] = useSearchParams()
  const q = searchParams.get('q') ?? ''
  const [search, setSearch] = useState(q)
  const list = useTransactions({
    kind: kind || undefined,
    q: search.trim() || undefined,
    include_voided: true,
  })
  const toast = useToast()

  const accounts = useAccounts()
  const accountOptions = (accounts.data ?? []).map((a) => ({ value: a.id, label: a.name }))
  const parties = useParties()
  const partyOptions = (parties.data ?? []).map((p) => ({ value: p.id, label: p.name }))

  const create = useCreateTransaction()
  const form = useForm<TxValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      kind: 'expense',
      amount_rial: 0n,
      occurred_on: '',
      account_id: '',
      category_id: '',
      party_id: '',
      description: '',
    },
  })
  const watchKind = useWatch({ control: form.control, name: 'kind' })
  const categories = useCategories(watchKind)
  const categoryOptions = (categories.data ?? []).map((c) => ({ value: c.id, label: c.name }))

  const onSubmit = (values: TxValues) => {
    create.mutate(
      {
        kind: values.kind,
        amount_rial: values.amount_rial,
        occurred_on: values.occurred_on,
        account_id: values.account_id,
        category_id: values.category_id,
        party_id: values.party_id || undefined,
        description: values.description?.trim() || undefined,
      },
      {
        onSuccess: (result) => {
          toast(
            result.negative_balance_warning
              ? 'تراکنش ثبت شد؛ موجودی حساب منفی شد.'
              : 'تراکنش ثبت شد.',
          )
          form.reset()
          setOpen(false)
        },
        onError: (error) => {
          toast(error instanceof ApiError ? error.message : 'ثبت تراکنش ناموفق بود.', 'error')
        },
      },
    )
  }

  return (
    <div>
      <PageHeader
        title="تراکنش‌ها"
        description="درآمد و هزینه‌های خود را اینجا ثبت و پیگیری کنید."
        actionLabel="ثبت تراکنش"
        onAction={() => setOpen(true)}
      />

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <SegmentedControl
          ariaLabel="نوع تراکنش"
          options={KIND_OPTIONS}
          value={kind}
          onChange={setKind}
        />
        <label className="relative min-w-44 flex-1 sm:max-w-64">
          <span className="sr-only">جستجو در تراکنش‌ها</span>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="جستجو در شرح و طرف حساب…"
            className="w-full rounded-full border border-surface-line bg-white px-3 py-1.5 text-xs text-ink-700 placeholder:text-ink-400 focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500"
          />
        </label>
      </div>

      {list.isPending ? (
        <Skeleton className="h-40" />
      ) : list.isError ? (
        <ErrorState message="بارگذاری تراکنش‌ها ناموفق بود." onRetry={() => void list.refetch()} />
      ) : list.data.length === 0 ? (
        <EmptyState title="تراکنشی نیست" message="اولین درآمد یا هزینهٔ خود را ثبت کنید." />
      ) : (
        <section className="overflow-hidden rounded-card bg-white shadow-card">
          <ul className="divide-y divide-surface-line">
            {list.data.map((tx) => (
              <li
                key={tx.id}
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold">
                    {tx.description?.trim() || TRANSACTION_KIND_LABELS[tx.kind]}
                  </p>
                  <p className="text-xs text-ink-500">
                    {tx.occurred_on_jalali} · {TRANSACTION_KIND_LABELS[tx.kind]}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {tx.status === 'voided' && <Badge tone="neutral">باطل‌شده</Badge>}
                  <span
                    className={`text-sm font-bold tabular-nums ${
                      tx.kind === 'expense' ? 'text-expense-500' : 'text-primary-700'
                    }`}
                  >
                    {tx.kind === 'expense' ? '−' : '+'}
                    <Money rial={tx.amount_rial} showUnit={false} />
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="ثبت تراکنش">
        {accounts.data && accounts.data.length === 0 ? (
          <EmptyState title="ابتدا یک حساب ثبت کنید" message="تراکنش به یک حساب نیاز دارد." />
        ) : (
          <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
            <Controller
              control={form.control}
              name="kind"
              render={({ field }) => (
                <Field label="نوع" required>
                  <SegmentedControl
                    ariaLabel="نوع تراکنش"
                    options={[
                      { value: 'income' as const, label: 'درآمد' },
                      { value: 'expense' as const, label: 'هزینه' },
                    ]}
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
            <Controller
              control={form.control}
              name="occurred_on"
              render={({ field, fieldState }) => (
                <DateField
                  label="تاریخ"
                  required
                  value={field.value}
                  onChange={field.onChange}
                  error={fieldState.error?.message}
                />
              )}
            />
            <Field label="حساب" required error={form.formState.errors.account_id?.message}>
              <SelectField
                placeholder={accounts.isPending ? 'در حال بارگذاری…' : 'انتخاب کنید'}
                options={accountOptions}
                disabled={accounts.isPending}
                {...form.register('account_id')}
              />
            </Field>
            <Field label="دسته‌بندی" required error={form.formState.errors.category_id?.message}>
              <SelectField
                placeholder={categories.isPending ? 'در حال بارگذاری…' : 'انتخاب کنید'}
                options={categoryOptions}
                disabled={categories.isPending}
                {...form.register('category_id')}
              />
            </Field>
            <Field label="شخص" hint="اختیاری">
              <SelectField
                placeholder="— انتخاب کنید —"
                options={partyOptions}
                {...form.register('party_id')}
              />
            </Field>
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
        )}
      </Modal>
    </div>
  )
}
