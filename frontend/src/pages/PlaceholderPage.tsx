import type { NavItem } from '@/config/navigation'

export function PlaceholderPage({ item }: { item: NavItem }) {
  const Icon = item.icon
  return (
    <section className="grid place-items-center gap-3 rounded-card bg-surface-card px-6 py-16 text-center shadow-card">
      <span className="grid size-14 place-items-center rounded-full bg-primary-50 text-primary-600">
        <Icon className="size-7" aria-hidden="true" />
      </span>
      <h1 className="text-lg font-bold">{item.label}</h1>
      <p className="max-w-sm text-sm text-ink-500">
        این بخش در حال ساخت است و به‌زودی در دسترس خواهد بود.
      </p>
    </section>
  )
}
