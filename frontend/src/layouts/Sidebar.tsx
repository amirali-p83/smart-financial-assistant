import { Logo } from '@/components/Logo'
import { NavList } from '@/components/NavList'

/** Tablet (narrow) and desktop (wide) sidebar (desktop.html): white w-60 panel
 * with a hairline border on its leading edge (the right edge in RTL). In RTL,
 * `start` is the right edge. */
export function Sidebar() {
  return (
    <aside className="fixed inset-y-0 start-0 z-30 hidden w-52 select-none flex-col overflow-y-auto border-e border-slate-100 bg-white p-4 md:flex xl:w-60">
      <div className="mb-6 px-3 py-3">
        <Logo />
      </div>
      <nav aria-label="ناوبری اصلی">
        <NavList />
      </nav>
    </aside>
  )
}
