/**
 * Route guards. RequireAuth waits for the bootstrap refresh before deciding,
 * so a refresh in flight never flashes the login page at a logged-in user.
 * PublicOnly bounces authenticated users away from /login and /register.
 */

import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth'

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, initializing } = useAuth()
  const location = useLocation()
  if (initializing) return null // brief blank while the cookie refresh resolves
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return children
}

export function PublicOnly({ children }: { children: React.ReactNode }) {
  const { user, initializing } = useAuth()
  if (initializing) return null
  if (user) return <Navigate to="/" replace />
  return children
}
