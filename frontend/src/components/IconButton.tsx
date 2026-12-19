import clsx from 'clsx'
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react'

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Accessible name (icon-only buttons need one). */
  label: string
  children: ReactNode
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, children, className, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type="button"
      aria-label={label}
      className={clsx(
        'grid size-10 shrink-0 place-items-center rounded-full bg-white text-ink-700 shadow-card transition-colors hover:text-primary-600',
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  )
})
