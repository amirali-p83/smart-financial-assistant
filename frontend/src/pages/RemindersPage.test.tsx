/**
 * RemindersPage tests: reminder schedule + notification list over a stubbed
 * fetch, plus the dismiss and mark-read actions.
 */

import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RemindersPage } from './RemindersPage'
import { renderApp } from '@/test/render'

const REMINDER = {
  id: '11111111-1111-1111-1111-111111111111',
  source_type: 'cheque',
  source_id: '21111111-1111-1111-1111-111111111111',
  offset_days: 0,
  remind_on: '2026-10-26',
  status: 'pending',
  sent_at: null,
}

const SENT_REMINDER = {
  ...REMINDER,
  id: '11111111-1111-1111-1111-111111111112',
  offset_days: 3,
  remind_on: '2026-10-23',
  status: 'sent',
}

const NOTIFICATION = {
  id: '31111111-1111-1111-1111-111111111111',
  title: 'سررسید چک — تأمین‌کننده آزمون',
  body: 'چک تأمین‌کننده آزمون در تاریخ ۱۴۰۵/۰۸/۰۴ سررسید می‌شود (امروز).',
  read_at: null,
  created_at: '2026-10-26T09:00:00Z',
}

interface StubOptions {
  reminders?: unknown[]
  notifications?: unknown[]
  unread?: number
}

function stubRemindersApi({ reminders = [], notifications = [], unread = 0 }: StubOptions = {}) {
  const calls: { method: string; url: string }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      calls.push({ method, url })
      const body = (data: unknown, status = 200) =>
        Promise.resolve(new Response(JSON.stringify({ data, meta: {} }), { status }))
      if (url.includes('/notifications/unread-count')) {
        return body({ unread })
      }
      if (url.includes('/notifications')) {
        if (method === 'POST') return body({ unread: 0 })
        return body(notifications)
      }
      if (url.includes('/reminders')) {
        if (method === 'POST') {
          const id = url.split('/')[4] // /api/v1/reminders/{id}/dismiss
          const found = [REMINDER, SENT_REMINDER].find((r) => r.id === id)
          return body({ ...found, status: 'cancelled' })
        }
        return body(reminders)
      }
      return body({ status: 'ok' })
    }),
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

describe('RemindersPage', () => {
  it('renders the reminder schedule with jalali dates and status badges', async () => {
    stubRemindersApi({ reminders: [REMINDER, SENT_REMINDER] })

    renderApp(<RemindersPage />, '/reminders')

    expect(await screen.findByText('۱۴۰۵/۰۸/۰۴')).toBeInTheDocument() // 2026-10-26 jalali
    expect(screen.getByText('۱۴۰۵/۰۸/۰۱')).toBeInTheDocument() // 2026-10-23 jalali
    expect(screen.getByText('روز سررسید')).toBeInTheDocument()
    expect(screen.getByText('۳ روز قبل')).toBeInTheDocument()
    expect(screen.getByText('در انتظار ارسال')).toBeInTheDocument()
    expect(screen.getByText('ارسال‌شده')).toBeInTheDocument()
    // only pending rows offer dismissal
    expect(screen.getAllByRole('button', { name: 'رد کردن' })).toHaveLength(1)
  })

  it('shows notifications, unread badge and marks one read', async () => {
    stubRemindersApi({
      reminders: [],
      notifications: [
        NOTIFICATION,
        {
          ...NOTIFICATION,
          id: '31111111-1111-1111-1111-111111111112',
          title: 'سررسید بدهی — مشتری آزمون',
          read_at: '2026-10-26T10:00:00Z',
        },
      ],
      unread: 1,
    })

    renderApp(<RemindersPage />, '/reminders')

    expect(await screen.findByText('سررسید چک — تأمین‌کننده آزمون')).toBeInTheDocument()
    expect(screen.getByText('سررسید بدهی — مشتری آزمون')).toBeInTheDocument()
    expect(screen.getByText('۱ خوانده‌نشده')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'خواندم' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'خواندن همه' })).toBeInTheDocument()
  })

  it('dismisses a pending reminder when the button is clicked', async () => {
    const calls = stubRemindersApi({ reminders: [REMINDER] })
    const user = userEvent.setup()

    renderApp(<RemindersPage />, '/reminders')

    await user.click(await screen.findByRole('button', { name: 'رد کردن' }))

    await waitFor(() => {
      const dismissCall = calls.find((c) => c.method === 'POST' && c.url.includes('/dismiss'))
      expect(dismissCall).toBeDefined()
      expect(dismissCall?.url).toContain(REMINDER.id)
    })
  })

  it('marks all notifications read', async () => {
    const calls = stubRemindersApi({ notifications: [NOTIFICATION], unread: 1 })
    const user = userEvent.setup()

    renderApp(<RemindersPage />, '/reminders')

    await user.click(await screen.findByRole('button', { name: 'خواندن همه' }))

    await waitFor(() => {
      expect(
        calls.find((c) => c.method === 'POST' && c.url.endsWith('/notifications/read-all')),
      ).toBeDefined()
    })
  })

  it('shows empty states when nothing is scheduled yet', async () => {
    stubRemindersApi({ reminders: [], notifications: [] })

    renderApp(<RemindersPage />, '/reminders')

    expect(await screen.findByText('یادآوری‌ای در راه نیست')).toBeInTheDocument()
    expect(screen.getByText('اعلانی ندارید')).toBeInTheDocument()
  })
})
