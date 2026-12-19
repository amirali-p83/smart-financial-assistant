/**
 * Symbolic paywall for the assistant (v0.7.3 — placeholder flow, no real
 * charge): the QuickEntry (دستیار هوشمند) page is Pro-only. A user without
 * the (symbolic) subscription sees this lock screen with the plan summary and
 * a «خرید اشتراک پرو» button that leads to /pro/checkout.
 */

import { Link } from 'react-router-dom'
import { BadgeCheck, Lock, Mic, Sparkles } from 'lucide-react'
import { Card } from '@/components/ui/primitives'
import { PageHeader } from '@/components/ui/PageHeader'
import { PRO_CHECKOUT_ROUTE } from '@/pro/ProProvider'

const PRO_FEATURES: readonly string[] = [
  'ثبت تراکنش، چک و بدهی با گفتار و نوشتار آزاد',
  'پاسخ به سؤال‌های مالی («این ماه چقدر هزینه کردم؟»)',
  'تقویم شمسی هوشمند برای سررسید چک‌ها',
  'پیش‌نمایش و تأیید قبل از هر ثبت — بدون خطای واردکردن داده',
]

export function AssistantLockedPage() {
  return (
    <div className="mx-auto w-full max-w-xl">
      <PageHeader
        title="دستیار هوشمند"
        description="ثبت سریع مالی با زبان خودتان — ویژه‌ی اعضای پرو."
      />

      <Card className="p-6 text-center">
        <div className="mx-auto flex size-14 items-center justify-center rounded-full bg-primary-50 text-primary-600">
          <Lock className="size-7" aria-hidden />
        </div>
        <h2 className="mt-4 text-lg font-bold text-ink-900">این بخش مخصوص اشتراک پرو است</h2>
        <p className="mt-2 text-sm leading-6 text-ink-600">
          دستیار هوشمند فرمان‌های فارسی شما را به تراکنش، چک و بدهی تبدیل می‌کند.
          برای فعال‌سازی، اشتراک پرو را تهیه کنید.
        </p>

        <ul className="mt-5 space-y-2.5 text-right">
          {PRO_FEATURES.map((f) => (
            <li key={f} className="flex items-start gap-2 text-sm text-ink-700">
              <BadgeCheck className="mt-0.5 size-4 shrink-0 text-primary-600" aria-hidden />
              <span>{f}</span>
            </li>
          ))}
        </ul>

        <div className="mt-6 flex flex-col items-center gap-3">
          <Link
            to={PRO_CHECKOUT_ROUTE}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-primary-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600 sm:w-auto"
          >
            <Sparkles className="size-4" aria-hidden />
            خرید اشتراک پرو
          </Link>
          <p className="text-xs text-ink-400">
            <Mic className="mb-0.5 me-1 inline size-3.5" aria-hidden />
            پس از فعال‌سازی، همین‌جا دستیار برای شما باز می‌شود.
          </p>
        </div>
      </Card>
    </div>
  )
}
