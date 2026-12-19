/** Label + control wrapper with optional hint and error message. */

import clsx from 'clsx'
import { useId, type ReactNode } from 'react'

export interface FieldProps {
  label: ReactNode
  htmlFor?: string
  hint?: string
  error?: string
  required?: boolean
  className?: string
  children: ReactNode
}

export function Field({ label, htmlFor, hint, error, required, className, children }: FieldProps) {
  const autoId = useId()
  const id = htmlFor ?? autoId
  const hintId = hint ? `${id}-hint` : undefined
  const errorId = error ? `${id}-error` : undefined
  return (
    <div className={clsx('flex flex-col gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-bold text-ink-700">
        {label}
        {required ? (
          <span aria-hidden className="ms-1 text-expense-500">
            *
          </span>
        ) : null}
      </label>
      {children}
      {hint && !error ? (
        <p id={hintId} className="text-xs text-ink-400">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} role="alert" className="text-xs font-bold text-expense-500">
          {error}
        </p>
      ) : null}
    </div>
  )
}
