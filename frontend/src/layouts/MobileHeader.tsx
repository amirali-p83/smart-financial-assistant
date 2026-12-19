import { Bell, Menu } from 'lucide-react'
import { forwardRef } from 'react'
import { Link } from 'react-router-dom'
import { IconButton } from '@/components/IconButton'
import { useUnreadCount } from '@/api/reminders'
import { toPersianDigits } from '@/lib/format'

interface MobileHeaderProps {
  onOpenMenu: () => void
}

/** Mobile header (Mobile.html): menu button at start (right in RTL), centered
 * brand + tagline, notification button with an unread badge at end. */
export const MobileHeader = forwardRef<HTMLButtonElement, MobileHeaderProps>(function MobileHeader(
  { onOpenMenu },
  menuButtonRef,
) {
  const { data: unread } = useUnreadCount()
  const count = unread?.unread ?? 0
  return (
    <header className="sticky top-0 z-20 flex items-center justify-between px-1 py-1 pt-[max(0.25rem,env(safe-area-inset-top))] md:hidden">
      <IconButton
        ref={menuButtonRef}
        label="باز کردن منو"
        onClick={onOpenMenu}
        className="border-none bg-transparent text-gray-700 shadow-none active:scale-95"
      >
        <Menu className="size-6" strokeWidth={2.2} aria-hidden="true" />
      </IconButton>

      <div className="min-w-0 flex-1 text-center leading-snug">
        <h1 className="text-base font-extrabold tracking-tight text-primary-600">
          دستیار مالی هوشمند
        </h1>
        <p className="mt-0.5 text-[11px] font-medium text-ink-400">همیشه کنار کسب‌وکار شما</p>
      </div>

      <Link
        to="/reminders"
        aria-label={count > 0 ? `اعلان‌ها (${count} خوانده‌نشده)` : 'اعلان‌ها'}
        className="relative grid size-10 place-items-center rounded-full text-primary-600 transition-colors active:scale-95"
      >
        <Bell className="size-6" strokeWidth={2} aria-hidden="true" />
        {count > 0 && (
          <span
            className="absolute end-1 top-1 grid min-w-4 place-items-center rounded-full bg-expense-500 px-1 text-[10px] font-bold leading-4 text-white"
            aria-hidden="true"
          >
            {toPersianDigits(String(count))}
          </span>
        )}
      </Link>
    </header>
  )
})
