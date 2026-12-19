import { expect, test } from '@playwright/test'

/**
 * Phase-4 acceptance scenario (docs/08): "ثبت چک ← داشبورد".
 *
 * Logs in as the seeded demo user, registers a new received cheque, confirms it
 * shows in the cheques list, then opens the dashboard and confirms the cheque
 * appears among the upcoming cheques. Runs across the three NFR-07 viewports.
 *
 * Pre-conditions (booted by scripts/run_e2e.sh):
 *  - API on :8000 with the demo seed (backend/scripts/seed_demo.py)
 *  - frontend preview on :5173
 */

const DEMO_EMAIL = 'demo@example.com'
const DEMO_PASSWORD = 'Zebra-4920'

/** A jalali yyyy/mm/dd string ~12 days from now, ASCII digits (DateField parses both). */
function jalaliDueDate(): string {
  const due = new Date(Date.now() + 12 * 86_400_000)
  const fmt = new Intl.DateTimeFormat('en-u-ca-persian', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    timeZone: 'Asia/Tehran',
  })
  const parts = Object.fromEntries(fmt.formatToParts(due).map((p) => [p.type, p.value]))
  return `${parts.year}/${parts.month}/${parts.day}`
}

test.beforeEach(async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('ایمیل').fill(DEMO_EMAIL)
  await page.getByLabel('رمز عبور').fill(DEMO_PASSWORD)
  await page.getByRole('button', { name: 'ورود' }).click()
  await expect(page).toHaveURL(/\/$|\/dashboard/i)
})

// Unique bank name identifies the row this run registered (the dashboard's
// upcoming list shows the cheque's bank_name, so we match on it everywhere).
let currentBankName = ''

test('register a cheque and see it on the dashboard', async ({ page }) => {
  const bankName = `E2E-Bank-${Date.now()}`
  currentBankName = bankName

  // --- register the cheque ---
  await page.goto('/cheques')
  await page.getByRole('button', { name: 'ثبت چک جدید' }).click()
  const modal = page.getByRole('dialog')
  // direction defaults to "received" — leave it.
  await modal.getByLabel('مبلغ').fill('2000000')
  await modal.getByLabel('نام شخص').fill('آقای آزمایش')
  await modal.getByPlaceholder('۱۴۰۵/۰۹/۲۵').fill(jalaliDueDate())
  // Bank name lives under the optional "جزئیات بیشتر" section.
  await modal.getByText('جزئیات بیشتر (اختیاری)').click()
  await modal.getByPlaceholder('مثلاً ملی').fill(bankName)
  await modal.getByRole('button', { name: 'ثبت چک', exact: true }).click()

  await expect(page.getByText('چک ثبت شد.')).toBeVisible()

  // --- it appears in the cheques list ---
  // Filter to pending-only: cancelled E2E cheques from earlier runs stay in the
  // unfiltered list (void-not-delete, ADR-0004) and can push it past page 1
  // (page_size=20), hiding the row we just created.
  await page.getByRole('combobox', { name: 'فیلتر وضعیت' }).selectOption('pending')
  await expect(page.getByText(bankName)).toBeVisible()

  // --- and on the dashboard's upcoming cheques ---
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /سلام/ })).toBeVisible()
  // The dashboard's upcoming list shows each cheque's bank_name; our unique
  // bankName identifies the row we just registered.
  const upcoming = page.locator('section.rounded-card').filter({ hasText: 'چک‌های سررسید نزدیک' })
  await expect(upcoming).toBeVisible()
  await expect(upcoming.getByText(bankName)).toBeVisible()
})

test.afterEach(async ({ request }) => {
  // Cancel the cheque this test registered. The dashboard's upcoming list shows only
  // the 5 oldest pending cheques; leftover E2E cheques from earlier viewport runs would
  // push the next viewport's cheque out of view. Rows are voided, never deleted (ADR-0004).
  const bankName = currentBankName
  if (!bankName) return
  const login = await request.post('/api/v1/auth/login', {
    data: { email: DEMO_EMAIL, password: DEMO_PASSWORD },
  })
  if (!login.ok()) return
  const token = (await login.json()).data.access_token as string
  const list = await request.get('/api/v1/cheques', {
    params: { status: 'pending' },
    headers: { Authorization: `Bearer ${token}` },
  })
  if (!list.ok()) return
  const rows = (await list.json()).data as { id: string; bank_name: string }[]
  const row = rows.find((r) => r.bank_name === bankName)
  if (row) {
    await request.post(`/api/v1/cheques/${row.id}/cancel`, {
      headers: { Authorization: `Bearer ${token}`, 'Idempotency-Key': `cleanup-${row.id}` },
    })
  }
})
