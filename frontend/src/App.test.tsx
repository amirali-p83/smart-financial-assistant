import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { App } from './App'
import { NAV_ITEMS } from './config/navigation'
import { renderApp } from './test/render'

function stubReadyEndpoint(ok: boolean) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        ok
          ? new Response(
              JSON.stringify({
                data: { status: 'ok', checks: { database: 'ok', redis: 'ok' } },
                meta: {},
              }),
            )
          : new Response(
              JSON.stringify({
                error: {
                  code: 'SERVICE_UNAVAILABLE',
                  message: 'x',
                  details: [{ component: 'redis', status: 'down' }],
                  request_id: 'r',
                },
              }),
              { status: 503 },
            ),
      ),
    ),
  )
}

beforeEach(() => {
  stubReadyEndpoint(true)
  // v0.7.4: the shell test asserts the mic FAB in the bottom bar — the
  // recorder variant is Pro-only; non-Pro renders the checkout lock link.
  localStorage.setItem('sfa.pro.active', '1')
})
afterEach(() => {
  vi.unstubAllGlobals()
  localStorage.removeItem('sfa.pro.active')
})

describe('App shell', () => {
  it('sets up the sidebar with all destinations and marks the current page', () => {
    renderApp(<App />, '/cheques')
    const sidebar = screen.getByRole('navigation', { name: 'ناوبری اصلی' })
    expect(within(sidebar).getAllByRole('link')).toHaveLength(NAV_ITEMS.length)
    expect(within(sidebar).getByRole('link', { name: 'چک‌ها' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('heading', { level: 1, name: 'چک‌ها' })).toBeInTheDocument()
  })

  it('shows four links plus the central hold-to-record mic button in the mobile bottom bar', () => {
    renderApp(<App />)
    const bottom = screen.getByRole('navigation', { name: 'ناوبری پایین' })
    expect(
      within(bottom)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['خانه', 'تراکنش‌ها', 'چک‌ها', 'گزارش‌ها'])
    // The FAB is a press-and-hold button, not a link: holding records inline
    // (transcript in a toast-style card) and a quick tap opens /quick-entry.
    expect(
      within(bottom).getByRole('button', { name: 'ضبط صدا (نگه دار و صحبت کن)' }),
    ).toBeInTheDocument()
    expect(within(bottom).getByText('ثبت صوتی')).toBeInTheDocument()
  })

  it('shows an unknown route as a not-found page', () => {
    renderApp(<App />, '/does-not-exist')
    expect(screen.getByRole('heading', { name: 'صفحه پیدا نشد' })).toBeInTheDocument()
  })

  it('shows a loading state, then the healthy state, on the dashboard', async () => {
    renderApp(<App />)
    expect(screen.getByText('در حال بررسی اتصال به سرور…')).toBeInTheDocument()
    expect(await screen.findByText('سرور و پایگاه داده در دسترس‌اند.')).toBeInTheDocument()
  })

  it('names the unavailable component when the API reports a failure', async () => {
    stubReadyEndpoint(false)
    renderApp(<App />)
    expect(await screen.findByText(/سرویس کش/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'بررسی دوباره' })).toBeInTheDocument()
  })

  it('shows a network-error message when the server is unreachable', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    )
    renderApp(<App />)
    expect(await screen.findByText(/ارتباط با سرور برقرار نشد/)).toBeInTheDocument()
  })
})

describe('Mobile drawer', () => {
  it('opens from the menu button, lists every destination, and closes with Escape', async () => {
    const user = userEvent.setup()
    renderApp(<App />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'باز کردن منو' }))
    const dialog = screen.getByRole('dialog', { name: 'منوی اصلی' })
    expect(within(dialog).getAllByRole('link')).toHaveLength(NAV_ITEMS.length)
    expect(within(dialog).getByRole('button', { name: 'بستن منو' })).toHaveFocus()

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'باز کردن منو' })).toHaveFocus()
  })

  it('closes after navigating to a destination', async () => {
    const user = userEvent.setup()
    renderApp(<App />)
    await user.click(screen.getByRole('button', { name: 'باز کردن منو' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('link', { name: 'تنظیمات' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'تنظیمات' })).toBeInTheDocument()
  })

  it('keeps keyboard focus inside the open drawer', async () => {
    const user = userEvent.setup()
    renderApp(<App />)
    await user.click(screen.getByRole('button', { name: 'باز کردن منو' }))
    const dialog = screen.getByRole('dialog')
    for (let i = 0; i < NAV_ITEMS.length + 3; i++) {
      await user.tab()
      expect(dialog).toContainElement(document.activeElement as HTMLElement)
    }
  })
})

describe('Header date', () => {
  it('shows today in the Jalali calendar', () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date('2026-10-25T12:00:00Z'))
    renderApp(<App />)
    expect(screen.getByText('یکشنبه ۳ آبان ۱۴۰۵')).toBeInTheDocument()
    vi.useRealTimers()
  })
})
