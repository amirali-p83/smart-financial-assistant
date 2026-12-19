import { Navigate, Route, Routes } from 'react-router-dom'
import { PublicOnly, RequireAuth } from '@/auth/guards'
import { AppShell } from '@/layouts/AppShell'
import { AccountsPage } from '@/pages/AccountsPage'
import { ChequesPage } from '@/pages/ChequesPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { DebtsPage } from '@/pages/DebtsPage'
import { LoginPage } from '@/pages/LoginPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { ProCheckoutPage } from '@/pages/ProCheckoutPage'
import { RegisterPage } from '@/pages/RegisterPage'
import { RemindersPage } from '@/pages/RemindersPage'
import { ReportsPage } from '@/pages/ReportsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { TransactionsPage } from '@/pages/TransactionsPage'
import { QuickEntryGate } from '@/pro/QuickEntryGate'

export function App() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        }
      />
      <Route
        path="/register"
        element={
          <PublicOnly>
            <RegisterPage />
          </PublicOnly>
        }
      />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="/quick-entry" element={<QuickEntryGate />} />
        <Route path="/pro/checkout" element={<ProCheckoutPage />} />
        <Route path="/transactions" element={<TransactionsPage />} />
        <Route path="/accounts" element={<AccountsPage />} />
        <Route path="/cheques" element={<ChequesPage />} />
        <Route path="/debts" element={<DebtsPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/reminders" element={<RemindersPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      {/* The dedicated parties page was removed; party names are entered inline
          when registering a cheque or debt. Old bookmarks redirect home. */}
      <Route path="/parties" element={<Navigate to="/" replace />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
