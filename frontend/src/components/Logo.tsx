import { Leaf } from 'lucide-react'

/** Brand mark: leaf in an emerald-100 circle + bold name (desktop.html sidebar). */
export function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary-100 text-primary-600">
        <Leaf className="size-5 fill-current" strokeWidth={0} aria-hidden="true" />
      </span>
      <span className="text-base font-bold leading-tight text-ink-800">دستیار مالی هوشمند</span>
    </div>
  )
}
