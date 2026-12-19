/** Text input matching the design tokens (docs/09 §9.1). */

import clsx from 'clsx'
import { forwardRef, type InputHTMLAttributes } from 'react'

export interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean
}

export const TextField = forwardRef<HTMLInputElement, TextFieldProps>(function TextField(
  { className, invalid, ...rest },
  ref,
) {
  return (
    <input
      ref={ref}
      className={clsx(
        'h-11 w-full rounded-control border bg-white px-3 text-sm text-ink-900',
        'placeholder:text-ink-400 focus:outline-none focus:ring-2 focus:ring-primary-500/40',
        invalid ? 'border-expense-500' : 'border-surface-line',
        className,
      )}
      aria-invalid={invalid || undefined}
      {...rest}
    />
  )
})
