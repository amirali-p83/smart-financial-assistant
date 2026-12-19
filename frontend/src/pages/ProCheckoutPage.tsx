/**
 * Symbolic payment gateway (v0.7.3 — placeholder, no real charge).
 *
 * Flow: plan summary → «پرداخت» (a short fake redirect animation) → success
 * step that flips the symbolic Pro flag and links back to the assistant.
 * When a real PSP (Zarinpal/…) is integrated, replace `pay()` with the actual
 * redirect and keep the rest of the UI.
 */

import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  BadgeCheck,
  CreditCard,
  Lock,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { Card } from '@/components/ui/primitives'
import { PageHeader } from '@/components/ui/PageHeader'
import { usePro } from '@/pro/ProProvider'

/** Symbolic plan: monthly Pro. Change here when real plans land. */
const PLAN = {
  name: 'اشتراک پرو — یک‌ماهه',
  priceToman: 149_000,
  perks: [
    'دستیار هوشمند (گفتار و متن فارسی)',
    'ثبت سریع چک، بدهی و تراکنش با پیش‌نمایش',
    'تقویم شمسی و یادآوری سررسید',
  ] as const,
}

type Step = 'summary' | 'redirecting' | 'success'

export function ProCheckoutPage() {
  const { isPro, activatePro } = usePro()
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>('summary')
  const timer = useRef<number | null>(null)

  const pay = () => {
    if (step !== 'summary') return
    setStep('redirecting')
    // Symbolic gateway handshake — a short pause standing in for the PSP
    // redirect. No network call, nothing is charged.
    timer.current = window.setTimeout(() => {
      activatePro()
      setStep('success')
    }, 1600)
  }

  if (isPro && step !== 'success') {
    // Already subscribed (e.g. navigated here twice): nothing to buy.
    return (
      <div className="mx-auto w-full max-w-xl">
        <PageHeader title="خرید اشتراک پرو" description="وضعیت اشتراک شما." />
        <Card className="p-6 text-center">
          <BadgeCheck className="mx-auto size-10 text-primary-600" aria-hidden />
          <p className="mt-3 text-sm font-semibold text-ink-900">
            اشتراک پرو شما فعال است.
          </p>
          <Link
            to="/quick-entry"
            className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary-700 hover:underline"
          >
            رفتن به دستیار هوشمند
            <ArrowRight className="size-4" aria-hidden />
          </Link>
        </Card>
      </div>
    )
  }

  return (
    <div className="mx-auto w-full max-w-xl">
      <PageHeader
        title="خرید اشتراک پرو"
        description={
          step === 'success'
            ? 'پرداخت با موفقیت انجام شد.'
            : 'فعال‌سازی دستیار هوشمند (نمایش آزمایشی درگاه پرداخت).'
        }
      />

      {step === 'summary' && (
        <Card className="p-6">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-sm font-bold text-ink-900">{PLAN.name}</p>
              <ul className="mt-2 space-y-1.5">
                {PLAN.perks.map((perk) => (
                  <li key={perk} className="flex items-center gap-1.5 text-xs text-ink-600">
                    <BadgeCheck className="size-3.5 shrink-0 text-primary-600" aria-hidden />
                    {perk}
                  </li>
                ))}
              </ul>
            </div>
            <div className="shrink-0 rounded-xl bg-primary-50 px-4 py-3 text-center">
              <p className="text-lg font-black text-primary-700">
                {PLAN.priceToman.toLocaleString('fa-IR')}
              </p>
              <p className="text-[11px] text-primary-600">تومان / ماه</p>
            </div>
          </div>

          <button
            type="button"
            onClick={pay}
            className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-primary-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-600"
          >
            <CreditCard className="size-4" aria-hidden />
            پرداخت و فعال‌سازی
          </button>

          <p className="mt-3 flex items-center justify-center gap-1 text-[11px] text-ink-400">
            <ShieldCheck className="size-3.5" aria-hidden />
            این درگاه نمایشی است؛ مبلغی پرداخت نمی‌شود.
          </p>

          <button
            type="button"
            onClick={() => navigate(-1)}
            className="mt-2 w-full text-center text-xs text-ink-500 hover:text-ink-700"
          >
            بازگشت
          </button>
        </Card>
      )}

      {step === 'redirecting' && (
        <Card className="p-8 text-center">
          <div
            className="mx-auto size-10 animate-spin rounded-full border-2 border-primary-200 border-t-primary-600"
            role="status"
            aria-label="در حال انتقال به درگاه پرداخت"
          />
          <p className="mt-4 text-sm font-semibold text-ink-900">
            در حال انتقال به درگاه پرداخت…
          </p>
          <p className="mt-1 text-xs text-ink-400">لطفاً این صفحه را نبندید.</p>
        </Card>
      )}

      {step === 'success' && (
        <Card className="p-8 text-center">
          <div className="mx-auto flex size-14 items-center justify-center rounded-full bg-primary-50 text-primary-600">
            <Sparkles className="size-7" aria-hidden />
          </div>
          <p className="mt-4 text-base font-bold text-ink-900">
            اشتراک پرو فعال شد! 🎉
          </p>
          <p className="mt-2 text-sm leading-6 text-ink-600">
            دستیار هوشمند اکنون برای شما باز است. اولین فرمان خود را ثبت کنید.
          </p>
          <Link
            to="/quick-entry"
            className="mt-5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-primary-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-primary-700 sm:w-auto"
          >
            شروع استفاده از دستیار
            <ArrowRight className="size-4" aria-hidden />
          </Link>
          <p className="mt-3 flex items-center justify-center gap-1 text-[11px] text-ink-400">
            <Lock className="size-3" aria-hidden />
            پرداخت نمایشی — هیچ مبلغی از حساب شما کسر نشد.
          </p>
        </Card>
      )}
    </div>
  )
}
