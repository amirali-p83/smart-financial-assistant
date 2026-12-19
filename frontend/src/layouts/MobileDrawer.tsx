import { X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { IconButton } from '@/components/IconButton'
import { Logo } from '@/components/Logo'
import { NavList } from '@/components/NavList'

interface MobileDrawerProps {
  open: boolean
  onClose: () => void
}

const FOCUSABLE = 'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'

/** Full menu for small screens: every destination, so nothing is lost versus the sidebar. */
export function MobileDrawer({ open, onClose }: MobileDrawerProps) {
  const panelRef = useRef<HTMLDivElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    closeRef.current?.focus()
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onClose()
        return
      }
      if (event.key !== 'Tab' || !panelRef.current) return
      const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE))
      const first = items[0]
      const last = items[items.length - 1]
      if (!first || !last) return
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
    }
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-40 md:hidden">
      <div className="absolute inset-0 bg-ink-900/40" onClick={onClose} aria-hidden="true" />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label="منوی اصلی"
        className="absolute inset-y-0 start-0 flex w-72 max-w-[85vw] flex-col gap-5 overflow-y-auto bg-surface-sidebar p-4 shadow-card"
      >
        <div className="flex items-center justify-between">
          <Logo />
          <IconButton ref={closeRef} label="بستن منو" onClick={onClose}>
            <X className="size-5" aria-hidden="true" />
          </IconButton>
        </div>
        <nav aria-label="منوی کامل">
          <NavList onNavigate={onClose} />
        </nav>
      </div>
    </div>
  )
}
