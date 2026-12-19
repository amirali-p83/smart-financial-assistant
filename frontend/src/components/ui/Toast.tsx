/**
 * Toast provider. The hook + context live in ./useToast so this file is a pure
 * component boundary for fast refresh. Auto-dismiss 5s, error toasts 8s. RTL.
 */

import clsx from 'clsx'
import { useCallback, useMemo, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { ToastContext, type Toast } from './useToast'

let nextToastId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const push = useCallback((message: string, variant: Toast['variant'] = 'success') => {
    const id = nextToastId
    nextToastId += 1
    setToasts((current) => [...current, { id, message, variant }])
    const ttl = variant === 'error' ? 8000 : 5000
    window.setTimeout(() => {
      setToasts((current) => current.filter((toast) => toast.id !== id))
    }, ttl)
  }, [])

  const value = useMemo(() => push, [push])

  return (
    <ToastContext.Provider value={value}>
      {children}
      {createPortal(
        <div
          role="status"
          aria-live="polite"
          className="pointer-events-none fixed inset-x-4 top-4 z-[60] flex flex-col items-center gap-2 md:inset-x-auto md:start-6 md:items-start"
        >
          {toasts.map((toast) => (
            <div
              key={toast.id}
              className={clsx(
                'pointer-events-auto w-full max-w-sm rounded-card px-4 py-3 text-sm font-bold shadow-card',
                toast.variant === 'error'
                  ? 'bg-expense-500 text-white'
                  : toast.variant === 'info'
                    ? 'bg-ink-900 text-white'
                    : 'bg-primary-600 text-white',
              )}
            >
              {toast.message}
            </div>
          ))}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  )
}
