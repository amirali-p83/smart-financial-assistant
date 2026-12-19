/**
 * Accounts page. Lists accounts with their live balance (opening + ledger) and a
 * create modal (name, type, opening balance). No Idempotency-Key (not required).
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { useState } from 'react'
import { Controller, useForm } from 'react-hook-form'
import { z } from 'zod'
import { useToast } from '@/components/ui/useToast'
import { AmountInput } from '@/components/ui/AmountInput'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Modal } from '@/components/ui/Modal'
import { Money } from '@/components/ui/Money'
import { PageHeader } from '@/components/ui/PageHeader'
import { SegmentedControl } from '@/components/ui/primitives'
import { TextField } from '@/components/ui/TextField'
import { Badge, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import { useAccounts, useCreateAccount, type AccountType } from '@/api/resources'
import { ACCOUNT_TYPE_LABELS } from '@/lib/labels'
import { ApiError } from '@/api/client'

const schema = z.object({
  name: z.string().trim().min(1, 'نام حساب را وارد کنید.').max(120),
  type: z.enum(['cash', 'bank', 'pos', 'other']),
  opening_balance_rial: z.custom<bigint>(
    (v) => typeof v === 'bigint' && v >= 0n,
    'مبلغ را درست وارد کنید.',
  ),
})
type AccountValues = z.infer<typeof schema>

const TYPE_OPTIONS = [
  { value: 'cash' as const, label: 'نقد' },
  { value: 'bank' as const, label: 'بانک' },
  { value: 'pos' as const, label: 'POS' },
  { value: 'other' as const, label: 'سایر' },
]

export function AccountsPage() {
  const [open, setOpen] = useState(false)
  const accounts = useAccounts()
  const toast = useToast()
  const create = useCreateAccount()
  const form = useForm<AccountValues>({
    resolver: zodResolver(schema),
    defaultValues: { name: '', type: 'cash', opening_balance_rial: 0n },
  })

  const onSubmit = (values: AccountValues) => {
    create.mutate(
      {
        name: values.name.trim(),
        type: values.type as AccountType,
        opening_balance_rial: values.opening_balance_rial,
      },
      {
        onSuccess: () => {
          toast('حساب ساخته شد.')
          form.reset()
          setOpen(false)
        },
        onError: (error) => {
          toast(error instanceof ApiError ? error.message : 'ساخت حساب ناموفق بود.', 'error')
        },
      },
    )
  }

  return (
    <div>
      <PageHeader
        title="حساب‌ها"
        description="حساب‌های نقد، بانکی و POS با موجودی لحظه‌ای."
        actionLabel="حساب جدید"
        onAction={() => setOpen(true)}
      />

      {accounts.isPending ? (
        <Skeleton className="h-40" />
      ) : accounts.isError ? (
        <ErrorState
          message="بارگذاری حساب‌ها ناموفق بود."
          onRetry={() => void accounts.refetch()}
        />
      ) : accounts.data.length === 0 ? (
        <EmptyState title="حسابی ثبت نشده" message="اولین حساب (نقد یا بانک) را اضافه کنید." />
      ) : (
        <section className="overflow-hidden rounded-card bg-white shadow-card">
          <ul className="divide-y divide-surface-line">
            {accounts.data.map((a) => (
              <li key={a.id} className="flex items-center justify-between gap-2 px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold">{a.name}</p>
                  <div className="flex items-center gap-2 text-xs text-ink-500">
                    <Badge tone="neutral">{ACCOUNT_TYPE_LABELS[a.type]}</Badge>
                    {a.is_archived ? <Badge tone="neutral">بایگانی</Badge> : null}
                  </div>
                </div>
                <span
                  className={`text-sm font-bold tabular-nums ${
                    a.balance_rial != null && a.balance_rial < 0
                      ? 'text-expense-500'
                      : 'text-ink-900'
                  }`}
                >
                  <Money rial={a.balance_rial ?? a.opening_balance_rial} />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Modal open={open} onClose={() => setOpen(false)} title="حساب جدید">
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <Field label="نام حساب" required error={form.formState.errors.name?.message}>
            <TextField placeholder="مثلاً صندوق فروشگاه" {...form.register('name')} />
          </Field>
          <Controller
            control={form.control}
            name="type"
            render={({ field }) => (
              <Field label="نوع" required>
                <SegmentedControl
                  ariaLabel="نوع حساب"
                  options={TYPE_OPTIONS}
                  value={field.value}
                  onChange={field.onChange}
                />
              </Field>
            )}
          />
          <Field
            label="موجودی اولیه"
            required
            hint="به تومان وارد کنید."
            error={form.formState.errors.opening_balance_rial?.message}
          >
            <Controller
              control={form.control}
              name="opening_balance_rial"
              render={({ field }) => (
                <AmountInput value={field.value} onChange={field.onChange} unit="toman" />
              )}
            />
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
              ساخت حساب
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}
