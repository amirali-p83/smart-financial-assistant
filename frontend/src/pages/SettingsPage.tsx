/**
 * Settings page. Lets the user switch display unit (toman/rial); the choice is
 * read/written through GET/PATCH /me/settings and every Money re-renders on
 * invalidation.
 */

import { useSettings, useUpdateSettings } from '@/settings/useSettings'
import { PageHeader } from '@/components/ui/PageHeader'
import { Field } from '@/components/ui/Field'
import { SegmentedControl } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/useToast'
import { Button } from '@/components/ui/Button'
import { useAuth } from '@/auth/useAuth'
import { ApiError } from '@/api/client'
import { ProSubscriptionCard } from '@/pro/ProSubscriptionCard'

export function SettingsPage() {
  const { user, logout } = useAuth()
  const { data, isPending, isError, refetch } = useSettings()
  const update = useUpdateSettings()
  const toast = useToast()

  return (
    <div>
      <PageHeader title="تنظیمات" description="ترجیحات نمایش و حساب کاربری." />
      {isPending ? (
        <p className="text-sm text-ink-500">در حال بارگذاری…</p>
      ) : isError ? (
        <p className="text-sm text-expense-500">
          بارگذاری تنظیمات ناموفق بود.{' '}
          <button className="font-bold underline" onClick={() => void refetch()}>
            تلاش دوباره
          </button>
        </p>
      ) : data ? (
        <section className="space-y-4 rounded-card bg-white p-5 shadow-card">
          <Field label="واحد نمایش مبالغ">
            <SegmentedControl
              ariaLabel="واحد نمایش"
              options={[
                { value: 'toman' as const, label: 'تومان' },
                { value: 'rial' as const, label: 'ریال' },
              ]}
              value={data.display_unit}
              onChange={(unit) =>
                update.mutate(
                  { display_unit: unit },
                  {
                    onSuccess: () => toast('تنظیمات ذخیره شد.'),
                    onError: (err) =>
                      toast(err instanceof ApiError ? err.message : 'ذخیره ناموفق بود.', 'error'),
                  },
                )
              }
            />
          </Field>
          <div className="border-t border-surface-line pt-4">
            <p className="text-sm text-ink-700">
              واردشده به‌عنوان: <span className="font-bold">{user?.email}</span>
            </p>
            <p className="mt-1 text-sm text-ink-500">{user?.business_name}</p>
          </div>
          <Button variant="danger" onClick={() => void logout()}>
            خروج از حساب
          </Button>
        </section>
      ) : null}
      {/* v0.7.4: symbolic Pro subscription — independent of settings loading. */}
      <div className="mt-5">
        <ProSubscriptionCard />
      </div>
    </div>
  )
}
