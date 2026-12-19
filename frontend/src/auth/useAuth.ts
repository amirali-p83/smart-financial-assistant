/**
 * Auth context + hook, isolated from the <AuthProvider> component so fast
 * refresh can treat the component file as a pure component boundary.
 */

import { createContext, useContext } from 'react'
import type { AuthUser } from '@/api/session'

export interface AuthState {
  user: AuthUser | null
  /** True until the first bootstrap refresh resolves (or fails). */
  initializing: boolean
  login: (email: string, password: string) => Promise<AuthUser>
  register: (input: {
    business_name: string
    email: string
    full_name: string
    password: string
  }) => Promise<AuthUser>
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>')
  return ctx
}
