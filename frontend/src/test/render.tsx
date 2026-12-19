import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { AuthProvider } from '@/auth/AuthProvider'
import { ToastProvider } from '@/components/ui/Toast'
import { ProProvider } from '@/pro/ProProvider'
import { setSession, type AuthUser } from '@/api/session'

const TEST_USER: AuthUser = {
  id: '00000000-0000-0000-0000-000000000001',
  email: 'test@example.com',
  full_name: 'کاربر آزمایشی',
  business_name: 'کسب‌وکار آزمایشی',
}

/**
 * Renders the app with the same providers main.tsx installs (QueryClient,
 * AuthProvider, ProProvider, ToastProvider) and an already-authenticated
 * session, so route guards render their content instead of redirecting to
 * /login. The symbolic Pro flag starts inactive (default user is not Pro).
 */
export function renderApp(ui: ReactElement, route = '/') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  setSession('test-access-token', TEST_USER)
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ProProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
          </ToastProvider>
        </ProProvider>
      </AuthProvider>
    </QueryClientProvider>,
  )
}
