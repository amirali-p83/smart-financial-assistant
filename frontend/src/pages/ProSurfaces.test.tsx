/**
 * v0.7.4 regression: the symbolic Pro paywall must cover EVERY assistant
 * surface, not just the /quick-entry route:
 *
 *  1. Mobile bottom-bar FAB (HoldMicFab): non-Pro gets a lock link to the
 *     checkout — no recording button, no transcribe call possible.
 *  2. Dashboard assistant card: non-Pro sees the upgrade card, not the
 *     text input / voice recorder.
 *  3. Settings shows the symbolic subscription state card.
 *  4. After (symbolic) activation the FAB becomes a recorder again and the
 *     dashboard card shows the real input.
 */

import { cleanup, screen } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { DashboardPage } from './DashboardPage'
import { SettingsPage } from './SettingsPage'
import { ProCheckoutPage } from './ProCheckoutPage'
import { AppShell } from '@/layouts/AppShell'
import { renderApp } from '@/test/render'

afterEach(() => {
  cleanup()
  localStorage.removeItem('sfa.pro.active')
})

function renderShell(route: string) {
  return renderApp(
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/pro/checkout" element={<ProCheckoutPage />} />
      </Route>
    </Routes>,
    route,
  )
}

describe('symbolic Pro paywall — all assistant surfaces (v0.7.4)', () => {
  it('locks the mobile voice FAB for non-Pro users', () => {
    localStorage.removeItem('sfa.pro.active')
    renderShell('/')

    // the FAB is a checkout link, NOT a record button
    const lockLink = screen.getByRole('link', { name: /نیازمند اشتراک پرو/ })
    expect(lockLink).toHaveAttribute('href', '/pro/checkout')
    expect(screen.queryByRole('button', { name: /ضبط صدا/ })).not.toBeInTheDocument()
  })

  it('replaces the dashboard assistant input with an upgrade card', () => {
    localStorage.removeItem('sfa.pro.active')
    renderShell('/')

    expect(
      screen.queryByPlaceholderText('بنویسید یا میکروفون را نگه دارید…'),
    ).not.toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /خرید اشتراک پرو/ }).length).toBeGreaterThan(0)
  })

  it('shows the subscription state on the settings page', () => {
    localStorage.removeItem('sfa.pro.active')
    renderShell('/settings')

    expect(screen.getByText('اشتراک پرو')).toBeInTheDocument()
    expect(screen.getByText(/غیرفعال/)).toBeInTheDocument()
  })

  it('restores the FAB and dashboard input once Pro is active', () => {
    localStorage.setItem('sfa.pro.active', '1')
    renderShell('/')

    // Pro unlocks BOTH recorders: the bottom-bar FAB and the dashboard card.
    expect(screen.getAllByRole('button', { name: /ضبط صدا/ }).length).toBe(2)
    expect(
      screen.getByPlaceholderText('بنویسید یا میکروفون را نگه دارید…'),
    ).toBeInTheDocument()
  })
})
