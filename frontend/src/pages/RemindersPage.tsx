/**
 * Reminders page (docs/09): the user's reminder schedule and their in-app
 * notifications, fed by the background job (FR-09).
 *
 * Two sections:
 *  - یادآوری‌ها: pending/sent reminder rows (source, remind-on date, offset),
 *    with a dismiss action for pending ones so they never notify.
 *  - اعلان‌ها: what the engine actually delivered; unread items are
 *    highlighted and can be marked read individually or all at once.
 *
 * This page is read-only apart from dismiss/mark-read — the schedule itself is
 * produced by the Celery job from each user's reminder_offsets setting
 * (Settings page), never edited here.
 */

import { Bell, BellOff, CalendarClock, Check, CheckCheck } from 'lucide-react'
import { PageHeader } from '@/components/ui/PageHeader'
import { Badge, EmptyState, ErrorState, Skeleton } from '@/components/ui/primitives'
import { useToast } from '@/components/ui/useToast'
import {
  useDismissReminder,
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  useNotifications,
  useReminders,
  type NotificationView,
  type ReminderView,
} from '@/api/reminders'
import {
  REMINDER_SOURCE_LABELS,
  REMINDER_STATUS_LABELS,
  REMINDER_STATUS_TONE,
} from '@/lib/labels'
import { formatJalaliInput, isoToJalali } from '@/lib/jalali'
import { toPersianDigits } from '@/lib/format'

/** "۱۴۰۵/۰۸/۰۴" for an ISO date (falls back to the raw string). */
function jalali(iso: string): string {
  const parts = isoToJalali(iso)
  return parts ? toPersianDigits(formatJalaliInput(...parts)) : iso
}

function offsetLabel(days: number): string {
  if (days === 0) return 'روز سررسید'
  return `${toPersianDigits(String(days))} روز قبل`
}

export function RemindersPage() {
  const reminders = useReminders()
  const notifications = useNotifications()
  const dismiss = useDismissReminder()
  const markRead = useMarkNotificationRead()
  const markAllRead = useMarkAllNotificationsRead()
  const toast = useToast()

  const unreadCount = notifications.data?.filter((n) => n.read_at === null).length ?? 0

  const onDismiss = (id: string) => {
    dismiss.mutate(id, {
      onSuccess: () => toast('یادآوری رد شد.'),
      onError: (error) => toast(error instanceof Error ? error.message : 'رد کردن ناموفق بود.', 'error'),
    })
  }

  const onMarkAll = () => {
    markAllRead.mutate(undefined, {
      onSuccess: () => toast('همه‌ی اعلان‌ها خوانده شد.'),
    })
  }

  return (
    <div className="space-y-8">
      <PageHeader
        title="یادآوری‌ها و اعلان‌ها"
        description="زمان‌بندی یادآوری سررسید چک‌ها و بدهی‌ها، و اعلان‌هایی که سیستم برایتان ارسال کرده است."
      />

      {/* ---------------------------------------------------------- reminders */}
      <section className="space-y-3">
        <h2 className="flex items-center gap-2 text-base font-bold text-ink-800">
          <CalendarClock className="size-4 text-primary-600" aria-hidden="true" />
          برنامه‌ی یادآوری
        </h2>

        {reminders.isPending && <Skeleton className="h-24 w-full rounded-card" />}

        {reminders.isError && (
          <ErrorState
            message="بارگذاری یادآوری‌ها ناموفق بود."
            onRetry={() => reminders.refetch()}
          />
        )}

        {reminders.data && reminders.data.length === 0 && (
          <EmptyState
            title="یادآوری‌ای در راه نیست"
            message="برای چک‌ها و بدهی‌های دارای سررسید، اینجا برنامه‌ی یادآوری (۷، ۳ و ۰ روز قبل) نمایش داده می‌شود."
          />
        )}

        {reminders.data && reminders.data.length > 0 && (
          <ul className="divide-y divide-slate-100 overflow-hidden rounded-card bg-surface-card shadow-card">
            {reminders.data.map((r) => (
              <ReminderRow
                key={r.id}
                reminder={r}
                dismissing={dismiss.isPending && dismiss.variables === r.id}
                onDismiss={() => onDismiss(r.id)}
              />
            ))}
          </ul>
        )}
      </section>

      {/* ----------------------------------------------------- notifications */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-bold text-ink-800">
            <Bell className="size-4 text-primary-600" aria-hidden="true" />
            اعلان‌ها
            {unreadCount > 0 && (
              <Badge tone="red">{toPersianDigits(String(unreadCount))} خوانده‌نشده</Badge>
            )}
          </h2>
          {unreadCount > 0 && (
            <button
              type="button"
              onClick={onMarkAll}
              disabled={markAllRead.isPending}
              className="flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-bold text-primary-600 transition-colors hover:bg-primary-50 disabled:opacity-50"
            >
              <CheckCheck className="size-4" aria-hidden="true" />
              خواندن همه
            </button>
          )}
        </div>

        {notifications.isPending && <Skeleton className="h-24 w-full rounded-card" />}

        {notifications.isError && (
          <ErrorState
            message="بارگذاری اعلان‌ها ناموفق بود."
            onRetry={() => notifications.refetch()}
          />
        )}

        {notifications.data && notifications.data.length === 0 && (
          <EmptyState
            title="اعلانی ندارید"
            message="وقتی سررسید چک یا بدهی نزدیک شود، اعلانش اینجا و روی زنگ بالا ظاهر می‌شود."
          />
        )}

        {notifications.data && notifications.data.length > 0 && (
          <ul className="divide-y divide-slate-100 overflow-hidden rounded-card bg-surface-card shadow-card">
            {notifications.data.map((n) => (
              <NotificationRow
                key={n.id}
                notification={n}
                onMarkRead={() => markRead.mutate(n.id)}
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}

function ReminderRow({
  reminder,
  dismissing,
  onDismiss,
}: {
  reminder: ReminderView
  dismissing: boolean
  onDismiss: () => void
}) {
  const dismissible = reminder.status === 'pending'
  return (
    <li className="flex flex-wrap items-center gap-3 px-4 py-3 sm:flex-nowrap">
      <span className="grid size-9 shrink-0 place-items-center rounded-full bg-primary-50 text-primary-600">
        <CalendarClock className="size-4" aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold text-ink-800">
          {REMINDER_SOURCE_LABELS[reminder.source_type]}
          <span className="mx-1 text-ink-400">·</span>
          <time>{jalali(reminder.remind_on)}</time>
        </p>
        <p className="text-xs text-ink-500">{offsetLabel(reminder.offset_days)}</p>
      </div>
      <Badge tone={REMINDER_STATUS_TONE[reminder.status]}>
        {REMINDER_STATUS_LABELS[reminder.status]}
      </Badge>
      {dismissible && (
        <button
          type="button"
          onClick={onDismiss}
          disabled={dismissing}
          className="flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-xs font-bold text-ink-600 transition-colors hover:bg-slate-50 disabled:opacity-50"
        >
          <BellOff className="size-3.5" aria-hidden="true" />
          رد کردن
        </button>
      )}
    </li>
  )
}

function NotificationRow({
  notification,
  onMarkRead,
}: {
  notification: NotificationView
  onMarkRead: () => void
}) {
  const unread = notification.read_at === null
  return (
    <li className={`flex items-start gap-3 px-4 py-3 ${unread ? 'bg-primary-50/40' : ''}`}>
      <span
        className={`mt-1 grid size-9 shrink-0 place-items-center rounded-full ${
          unread ? 'bg-expense-50 text-expense-500' : 'bg-surface-bg text-ink-400'
        }`}
      >
        <Bell className="size-4" aria-hidden="true" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-bold text-ink-800">{notification.title}</p>
        <p className="mt-0.5 text-xs leading-5 text-ink-500">{notification.body}</p>
      </div>
      {unread && (
        <button
          type="button"
          onClick={onMarkRead}
          title="علامت‌گذاری به‌عنوان خوانده‌شده"
          className="mt-1 flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-bold text-ink-600 transition-colors hover:bg-slate-50"
        >
          <Check className="size-3.5" aria-hidden="true" />
          خواندم
        </button>
      )}
    </li>
  )
}
