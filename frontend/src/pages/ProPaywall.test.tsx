/**
 * v0.7.3 regression: the symbolic Pro paywall around the assistant.
 *
 * 1. Without the (placeholder) subscription /quick-entry shows the lock
 *    screen and the assistant page itself never mounts.
 * 2. The lock screen funnels to /pro/checkout.
 * 3. «پرداخت و فعال‌سازی» (symbolic gateway) flips the Pro flag and the
 *    assistant route then renders the real QuickEntryPage.
 */

import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { ProCheckoutPage } from './ProCheckoutPage'
import { QuickEntryGate } from '@/pro/QuickEntryGate'
import { renderApp } from '@/test/render'

afterEach(() => {
  cleanup()
  localStorage.removeItem('sfa.pro.active')
})

describe('symbolic Pro paywall', () => {
  it('locks the assistant for non-Pro users and links to checkout', () => {
    localStorage.removeItem('sfa.pro.active')
    renderApp(
      <Routes>
        <Route path="/quick-entry" element={<QuickEntryGate />} />
        <Route path="/pro/checkout" element={<ProCheckoutPage />} />
      </Routes>,
      '/quick-entry',
    )

    // the lock screen, not the assistant
    expect(screen.getByText('این بخش مخصوص اشتراک پرو است')).toBeInTheDocument()
    expect(screen.queryByPlaceholderText(/فرمان خود را بنویسید/)).not.toBeInTheDocument()

    // and it funnels to the symbolic gateway
    const buy = screen.getByRole('link', { name: /خرید اشتراک پرو/ })
    expect(buy).toHaveAttribute('href', '/pro/checkout')
  })

  it('unlocks the assistant after the symbolic payment', async () => {
    localStorage.removeItem('sfa.pro.active')
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response(JSON.stringify({ data: [], meta: {} })))),
    )
    renderApp(
      <Routes>
        <Route path="/quick-entry" element={<QuickEntryGate />} />
        <Route path="/pro/checkout" element={<ProCheckoutPage />} />
      </Routes>,
      '/pro/checkout',
    )

    // plan summary → pay
    expect(screen.getByText('اشتراک پرو — یک‌ماهه')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /پرداخت و فعال‌سازی/ }))

    // symbolic redirect → success step
    await waitFor(
      () => expect(screen.getByText(/اشتراک پرو فعال شد/)).toBeInTheDocument(),
      { timeout: 3000 },
    )
    // the flag persisted (symbolic activation)
    expect(localStorage.getItem('sfa.pro.active')).toBe('1')

    // now the gate renders the real assistant page
    const { unmount } = renderApp(
      <Routes>
        <Route path="/quick-entry" element={<QuickEntryGate />} />
      </Routes>,
      '/quick-entry',
    )
    await waitFor(() =>
      expect(screen.getByPlaceholderText(/فرمان خود را بنویسید/)).toBeInTheDocument(),
    )
    unmount()
  })
})
