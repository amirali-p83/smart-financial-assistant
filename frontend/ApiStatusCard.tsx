import clsx from 'clsx'
import { CircleAlert, CircleCheck, LoaderCircle, RefreshCw } from 'lucide-react'
import { ApiError } from '@/api/client'
import { useReadiness } from '@/api/health'

const COMPONENT_LABELS: Record<string, string> = { database: 'پایگاه داده', redis: 'سرویس کش' }

/** Shows whether the browser can reach the API and whether the API can reach
 * its dependencies. `compact` renders a slim inline strip (used on the
 * dashboard so it doesn't push the content down between the welcome banner
 * and the summary cards); the default is the full card. */
export function ApiStatusCard({ compact = false }: { compact?: boolean }) {
  const { data, error, isPending, isFetching, refetch } = useReadiness()

  const down =
    error instanceof ApiError
      ? error.details.flatMap((d) =>
          d.component ? [COMPONENT_LABELS[d.component] ?? d.component] : [],
        )
      : []

  let tone = 'text-ink-700'
  let icon = <LoaderCircle className={clsx(compact ? 'size-3.5' : 'size-5', 'animate-spin')} aria-hidden="true" />
  let text = 'در حال بررسی اتصال به سرور…'

  if (data) {
    tone = 'text-primary-700'
    icon = <CircleCheck className={clsx(compact ? 'size-3.5' : 'size-5')} aria-hidden="true" />
    text = 'سرور و پایگاه داده در دسترس‌اند.'
  } else if (error) {
    tone = 'text-expense-500'
    icon = <CircleAlert className={clsx(compact ? 'size-3.5' : 'size-5')} aria-hidden="true" />
    text =
      error instanceof ApiError && error.status === 0
        ? error.message
        : down.length > 0
          ? `بخش‌های در دسترس نیستند: ${down.join('، ')}.`
          : 'اتصال به سرور برقرار نشد.'
  }

  if (compact) {
    return (
      <p
        role="status"
        className={clsx('flex items-center gap-1.5 text-[10px] md:text-xs', tone)}
      >
        {icon}
        {text}
        {!isPending && (
          <button
            type="button"
            onClick={() => void refetch()}
            disabled={isFetching}
            className="font-medium text-primary-600 hover:underline disabled:opacity-50"
          >
            بررسی دوباره
          </button>
        )}
      </p>
    )
  }

  return (
    <section
      aria-labelledby="api-status-title"
      className="flex flex-wrap items-center gap-3 rounded-card bg-surface-card p-4 shadow-card"
    >
      <h2 id="api-status-title" className="text-sm font-bold">
        وضعیت اتصال
      </h2>
      <p role="status" className={clsx('flex items-center gap-2 text-sm', tone)}>
        {icon}
        {text}
      </p>
      {!isPending && (
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="ms-auto flex items-center gap-1.5 rounded-control px-3 py-1.5 text-sm text-primary-700 hover:bg-primary-50 disabled:opacity-50"
        >
          <RefreshCw className={clsx('size-4', isFetching && 'animate-spin')} aria-hidden="true" />
          بررسی دوباره
        </button>
      )}
    </section>
  )
}
