/**
 * Accessible modal (dialog pattern): portal to body, focus trap, Esc to close,
 * body scroll lock, focus restored to the opener on close. On mobile (< 768px)
 * it renders as a bottom sheet instead of a centred dialog.
 */

import clsx from 'clsx'
import { useEffect, useId, useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

export interface ModalProps {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  /** Called on background click; defaults to onClose. */
  dismissible?: boolean
}

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function Modal({ open, onClose, title, children, dismissible = true }: ModalProps) {
  const panelRef = useRef<HTMLDivElement>(null)
  const openerRef = useRef<Element | null>(null)
  const titleId = useId()

  useEffect(() => {
    if (!open) return
    openerRef.current = document.activeElement
    const body = document.body
    const previousOverflow = body.style.overflow
    body.style.overflow = 'hidden'

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && dismissible) {
        event.stopPropagation()
        onClose()
        return
      }
      if (event.key === 'Tab' && panelRef.current) {
        const nodes = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
          (el) => el.offsetParent !== null,
        )
        if (nodes.length === 0) return
        const first = nodes[0] as HTMLElement
        const last = nodes[nodes.length - 1] as HTMLElement
        const active = document.activeElement
        if (event.shiftKey && (active === first || !panelRef.current.contains(active))) {
          event.preventDefault()
          last.focus()
        } else if (!event.shiftKey && (active === last || !panelRef.current.contains(active))) {
          event.preventDefault()
          first.focus()
        }
      }
    }

    document.addEventListener('keydown', onKeyDown, true)
    const observer = new MutationObserver(() => {
      // keep initial focus on the first control once content mounts
      if (panelRef.current && !panelRef.current.contains(document.activeElement)) {
        const first = panelRef.current.querySelector<HTMLElement>(FOCUSABLE)
        first?.focus()
      }
    })
    if (panelRef.current) {
      observer.observe(panelRef.current, { childList: true, subtree: true })
      const first = panelRef.current.querySelector<HTMLElement>(FOCUSABLE)
      first?.focus()
    }

    return () => {
      document.removeEventListener('keydown', onKeyDown, true)
      observer.disconnect()
      body.style.overflow = previousOverflow
      ;(openerRef.current as HTMLElement | null)?.focus?.()
    }
  }, [open, onClose, dismissible])

  if (!open) return null

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-ink-900/40 md:items-center"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && dismissible) onClose()
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className={clsx(
          'w-full bg-white shadow-card',
          'rounded-t-card md:rounded-card',
          'max-h-[92dvh] overflow-y-auto p-5 md:max-w-lg md:p-6',
        )}
      >
        <div className="mb-4 flex items-center justify-between gap-2">
          <h2 id={titleId} className="text-lg font-extrabold">
            {title}
          </h2>
          {dismissible ? (
            <button
              type="button"
              onClick={onClose}
              aria-label="بستن"
              className="grid size-9 place-items-center rounded-control text-ink-500 hover:bg-primary-50 hover:text-primary-700"
            >
              <span aria-hidden className="text-xl leading-none">
                ×
              </span>
            </button>
          ) : null}
        </div>
        {children}
      </div>
    </div>,
    document.body,
  )
}
