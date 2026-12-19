/** Page title + optional action button, with a consistent h1 for a11y/tests. */

import type { ReactNode } from 'react'
import { Button } from './Button'

export interface PageHeaderProps {
  title: string
  description?: string
  actionLabel?: string
  onAction?: () => void
  actionLoading?: boolean
  children?: ReactNode
}

export function PageHeader({
  title,
  description,
  actionLabel,
  onAction,
  actionLoading,
  children,
}: PageHeaderProps) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-extrabold md:text-2xl">{title}</h1>
        {description ? <p className="mt-1 text-sm text-ink-500">{description}</p> : null}
      </div>
      {children}
      {actionLabel && onAction ? (
        <Button onClick={onAction} loading={actionLoading}>
          {actionLabel}
        </Button>
      ) : null}
    </div>
  )
}
