import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <section className="grid place-items-center gap-3 rounded-card bg-surface-card px-6 py-16 text-center shadow-card">
      <h1 className="text-lg font-bold">صفحه پیدا نشد</h1>
      <p className="text-sm text-ink-500">آدرس واردشده وجود ندارد یا جابه‌جا شده است.</p>
      <Link
        to="/"
        className="rounded-control bg-primary-600 px-4 py-2 text-sm font-bold text-white"
      >
        بازگشت به داشبورد
      </Link>
    </section>
  )
}
