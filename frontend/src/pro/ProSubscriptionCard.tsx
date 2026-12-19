/**
 * v0.7.4: symbolic Pro subscription card for the settings page.
 *
 * Shows the (placeholder) subscription state, links to the symbolic checkout
 * when inactive, and allows deactivating the symbolic flag — handy while the
 * real billing backend does not exist yet. When real billing lands, replace
 * this whole card with the API-backed plan view.
 */

import { Link } from 'react-router-dom'
import { BadgeCheck, Sparkles } from 'lucide-react'
import { PRO_CHECKOUT_ROUTE, usePro } from '@/pro/ProProvider'

export function ProSubscriptionCard() {
  const { isPro, deactivatePro } = usePro()

  return (
    <section className="space-y-4 rounded-card bg-white p-5 shadow-card">
      <h2 className="text-sm font-bold text-ink-900">اشتراک پرو</h2>

      {isPro ? (
        <div className="space-y-3">
          <p className="flex items-center gap-2 text-sm text-ink-700">
            <BadgeCheck className="size-4 shrink-0 text-primary-600" aria-hidden />
            وضعیت: <span className="font-bold text-primary-700">فعال (نمایشی)</span>
          </p>
          <p className="text-xs leading-5 text-ink-500">
            دستیار هوشمند و ثبت صوتی برای شما باز است. این اشتراک نمادین است و مبلغی پرداخت
            نشده است.
          </p>
          <button
            type="button"
            onClick={deactivatePro}
            className="text-xs font-medium text-ink-500 underline hover:text-expense-600"
          >
            لغو اشتراک (نمایشی) و قفل کردن دستیار
          </button>
        </div>
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-ink-700">
            وضعیت: <span className="font-bold">غیرفعال</span>
          </p>
          <p className="text-xs leading-5 text-ink-500">
            دستیار هوشمند (ثبت با گفتار و زبان آزاد) ویژه‌ی اعضای پرو است.
          </p>
          <Link
            to={PRO_CHECKOUT_ROUTE}
            className="inline-flex items-center gap-1.5 rounded-xl bg-primary-600 px-4 py-2 text-xs font-bold text-white shadow-sm transition-colors hover:bg-primary-700"
          >
            <Sparkles className="size-3.5" aria-hidden />
            خرید اشتراک پرو
          </Link>
        </div>
      )}
    </section>
  )
}
