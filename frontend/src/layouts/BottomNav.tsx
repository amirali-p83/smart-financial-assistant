import clsx from 'clsx'
import { NavLink } from 'react-router-dom'
import { HoldMicFab } from '@/components/ui/HoldMicFab'
import { BOTTOM_NAV_ITEMS } from '@/config/navigation'

/**
 * Mobile bottom bar (code.html): white/95 blurred panel with rounded top
 * corners. Four regular destinations sit around a central prominent voice FAB
 * (size-16 gradient circle with a 4px white ring, pulled up by -mt-8 and
 * labelled «ثبت صوتی» underneath). The active tab is emerald.
 *
 * The FAB itself is HoldMicFab: press-and-HOLD records inline (transcript in a
 * toast-style card); a quick tap still opens /quick-entry.
 */
export function BottomNav() {
  // The FAB replaces the middle slot: خانه / تراکنش‌ها / [ثبت صوتی] / چک‌ها / گزارش‌ها
  const [home, transactions] = BOTTOM_NAV_ITEMS.filter((i) => i.bottom.order <= 2)
  const rest = BOTTOM_NAV_ITEMS.filter((i) => i.bottom.order > 2)

  return (
    <nav
      aria-label="ناوبری پایین"
      className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around rounded-t-2xl border-t border-slate-200/80 bg-white/95 px-3 py-1 pb-[env(safe-area-inset-bottom)] shadow-lg backdrop-blur-md md:hidden"
    >
      {home && <NavItem item={home} />}
      {transactions && <NavItem item={transactions} />}

      {/* Center: hold-to-record voice FAB (docs/07 §7.3) */}
      <div className="relative z-20 -mt-8 flex flex-1 flex-col items-center">
        <HoldMicFab />
      </div>

      {rest.map((item) => (
        <NavItem key={item.to} item={item} />
      ))}
    </nav>
  )
}

function NavItem({ item }: { item: (typeof BOTTOM_NAV_ITEMS)[number] }) {
  const { to, icon: Icon, bottom } = item
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        clsx(
          'flex flex-1 flex-col items-center gap-1 py-1 text-[10px]',
          isActive
            ? 'font-bold text-primary-600'
            : 'font-medium text-ink-400 hover:text-ink-500',
        )
      }
    >
      <Icon className="size-5" aria-hidden="true" />
      <span>{bottom.label}</span>
    </NavLink>
  )
}
