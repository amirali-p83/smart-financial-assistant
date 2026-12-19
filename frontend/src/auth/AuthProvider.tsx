/**
 * Auth provider: exposes the session user, loading state and login/logout
 * actions. The access token itself stays inside the session module; components
 * never read it. The hook + context live in ./useAuth so this file is a pure
 * component boundary for fast refresh.
 */

import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  getAccessToken,
  getCurrentUser,
  login as apiLogin,
  logout as apiLogout,
  onLogout,
  refreshAccessToken,
  register as apiRegister,
  type AuthUser,
} from '@/api/session'
import { AuthContext, type AuthState } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(getCurrentUser())
  // Bootstrap is needed only when there is no in-memory token yet (a full page
  // reload clears module state, but the refresh cookie may still be valid). When
  // a token is already present — SPA navigation, or a test that seeded a session —
  // there is nothing to bootstrap.
  const [initializing, setInitializing] = useState(() => getAccessToken() === null)
  const queryClient = useQueryClient()

  // Module-level session lives outside React; keep state in sync on hard resets.
  useEffect(() => {
    const unsubscribe = onLogout(() => {
      setUser(null)
      // Cached data belongs to the old session; drop it.
      queryClient.clear()
    })
    return unsubscribe
  }, [queryClient])

  // Bootstrap: on a full page load there is no in-memory token; the refresh cookie
  // may still hold a valid session. One quiet attempt, no user-visible error.
  useEffect(() => {
    if (!initializing) return
    let cancelled = false
    refreshAccessToken()
      .then((ok) => {
        if (!cancelled) setUser(ok ? getCurrentUser() : null)
      })
      .catch(() => {
        if (!cancelled) setUser(null)
      })
      .finally(() => {
        if (!cancelled) setInitializing(false)
      })
    return () => {
      cancelled = true
    }
  }, [initializing])

  const login = useCallback(async (email: string, password: string) => {
    const next = await apiLogin(email, password)
    setUser(next)
    return next
  }, [])

  const register = useCallback(
    async (input: {
      business_name: string
      email: string
      full_name: string
      password: string
    }) => {
      const next = await apiRegister(input)
      setUser(next)
      return next
    },
    [],
  )

  const logout = useCallback(async () => {
    await apiLogout()
    // session module already notified listeners (which cleared queries + user)
  }, [])

  const value = useMemo<AuthState>(
    () => ({ user, initializing, login, register, logout }),
    [user, initializing, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
