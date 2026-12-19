import clsx from 'clsx'
import { NavLink } from 'react-router-dom'
import { NAV_ITEMS } from '@/config/navigation'

interface NavListProps {
  onNavigate?: () => void
}

/** Full navigation list, shared by the sidebar and the mobile drawer
 * (desktop.html): text-xs font-medium items on rounded-xl pills; the active
 * item is an emerald-50 pill with emerald-700 text. */
export function NavList({ onNavigate }: NavListProps) {
  return (
    <ul className="list-none space-y-1.5 text-xs font-medium text-ink-700">
      {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
        <li key={to}>
          <NavLink
            to={to}
            end={to === '/'}
            onClick={onNavigate}
            className={({ isActive }) =>
              clsx(
                'flex items-center gap-3 rounded-xl px-3.5 py-2.5 transition-colors',
                isActive
                  ? 'bg-primary-50 font-semibold text-primary-700'
                  : 'text-ink-700 hover:bg-slate-50',
              )
            }
          >
            {({ isActive }) => (
              <>
                <Icon
                  className={clsx(
                    'size-4 shrink-0',
                    isActive ? 'text-primary-600' : 'text-ink-500',
                  )}
                  aria-hidden="true"
                />
                <span>{label}</span>
              </>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  )
}
