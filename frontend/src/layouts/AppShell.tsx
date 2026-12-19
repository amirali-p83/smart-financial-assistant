import { useCallback, useRef, useState } from 'react'
import { Outlet } from 'react-router-dom'
import { DueTodayDialog } from '@/components/DueTodayDialog'
import { BottomNav } from './BottomNav'
import { MobileDrawer } from './MobileDrawer'
import { MobileHeader } from './MobileHeader'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'

/**
 * Responsive application frame (docs/09-ui-design-system.md §9.3):
 *  - mobile  (< 768): header + bottom bar (with the central voice FAB) + drawer
 *  - tablet  (768–1199): narrow sidebar + top bar
 *  - desktop (>= 1200): wide sidebar + top bar
 */
export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButtonRef = useRef<HTMLButtonElement>(null)

  const closeMenu = useCallback(() => {
    setMenuOpen(false)
    menuButtonRef.current?.focus()
  }, [])

  return (
    <div className="min-h-dvh">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:start-3 focus:top-3 focus:z-50 focus:rounded-control focus:bg-white focus:px-4 focus:py-2 focus:shadow-card"
      >
        پرش به محتوای اصلی
      </a>
      <Sidebar />
      <div className="md:ms-52 xl:ms-60">
        <TopBar />
        <MobileHeader ref={menuButtonRef} onOpenMenu={() => setMenuOpen(true)} />
        <main id="main" className="px-3.5 pb-36 pt-2 md:px-6 md:pb-10 md:pt-8">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
      <BottomNav />
      <MobileDrawer open={menuOpen} onClose={closeMenu} />
      {/* FR-09: ask about due cheques/debts on every app open */}
      <DueTodayDialog />
    </div>
  )
}
