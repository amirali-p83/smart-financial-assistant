/** Small state primitives: Spinner, Skeleton, EmptyState, ErrorState, Badge, Card, SegmentedControl. */

import clsx from 'clsx'
import type { ReactNode } from 'react'

export function Spinner({ label = 'در حال بارگذاری…' }: { label?: string }) {
  return (
    <span role="status" aria-label={label} className="inline-flex items-center gap-2">
      <span
        className="inline-block size-5 animate-spin rounded-full border-2 border-primary-100 border-t-primary-600 motion-reduce:animate-none"
        aria-hidden
      />
      <span className="text-sm text-ink-500">{label}</span>
    </span>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={clsx('animate-pulse rounded-control bg-primary-100/70', className)}
    />
  )
}

export function EmptyState({ title, message }: { title: string; message: string }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-card border border-dashed border-surface-line bg-white px-6 py-10 text-center">
      <p className="font-bold text-ink-700">{title}</p>
      <p className="max-w-sm text-sm text-ink-500">{message}</p>
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex flex-col items-center gap-3 rounded-card bg-expense-50 px-6 py-8 text-center"
    >
      <p className="font-bold text-expense-500">{message}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="text-sm font-bold text-primary-600">
          تلاش مجدد
        </button>
      )}
    </div>
  )
}

export function Badge({
  children,
  tone = 'neutral',
}: {
  children: ReactNode
  tone?: 'neutral' | 'green' | 'red' | 'purple' | 'orange' | 'blue'
}) {
  const tones: Record<string, string> = {
    neutral: 'bg-surface-bg text-ink-700',
    green: 'bg-primary-50 text-primary-700',
    red: 'bg-expense-50 text-expense-500',
    purple: 'bg-debt-50 text-debt-500',
    orange: 'bg-receivable-50 text-receivable-500',
    blue: 'bg-debt-50 text-primary-700',
  }
  return (
    <span
      className={clsx('inline-block rounded-full px-2.5 py-0.5 text-xs font-bold', tones[tone])}
    >
      {children}
    </span>
  )
}

export function Card({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <section className={clsx('rounded-card bg-white p-5 shadow-card', className)}>
      {children}
    </section>
  )
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
}: {
  options: readonly { value: T; label: string }[]
  value: T
  onChange: (value: T) => void
  ariaLabel: string
}) {
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className="inline-flex rounded-control bg-surface-bg p-1"
    >
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          role="radio"
          aria-checked={value === opt.value}
          onClick={() => onChange(opt.value)}
          className={clsx(
            'rounded-control px-3 py-1.5 text-sm font-bold transition-colors',
            value === opt.value ? 'bg-white text-primary-600 shadow-card' : 'text-ink-500',
          )}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}
