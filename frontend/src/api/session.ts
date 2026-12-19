/**
 * In-memory access-token session (docs/adr/0006-auth-tokens.md).
 *
 * The access token never touches localStorage; it lives in module state only.
 * A single-flight refresh keeps concurrent 401s from issuing parallel POST
 * /auth/refresh calls: the first caller performs the refresh, the rest await the
 * same promise (refresh-cookie rotation would otherwise invalidate the losers).
 * A 10s REFRESH_RACE window is retried exactly once before logout.
 */

import { ApiError, apiRequest } from './client'

export interface AuthUser {
  id: string
  email: string
  full_name: string
  business_name: string
}

export interface TokenResponse {
  access_token: string
  expires_in: number
  token_type: string
  user: AuthUser
}

export interface LogoutListener {
  (): void
}

let accessToken: string | null = null
let currentUser: AuthUser | null = null
let logoutListeners: LogoutListener[] = []
let refreshPromise: Promise<boolean> | null = null

export function getAccessToken(): string | null {
  return accessToken
}

export function getCurrentUser(): AuthUser | null {
  return currentUser
}

export function setSession(token: string | null, user: AuthUser | null): void {
  accessToken = token
  currentUser = user
}

/** Registers a listener fired when the session becomes unrecoverable. */
export function onLogout(listener: LogoutListener): () => void {
  logoutListeners = [...logoutListeners, listener]
  return () => {
    logoutListeners = logoutListeners.filter((fn) => fn !== listener)
  }
}

function notifyLogout(): void {
  const listeners = logoutListeners
  logoutListeners = []
  accessToken = null
  currentUser = null
  for (const fn of listeners) fn()
}

export async function login(email: string, password: string): Promise<AuthUser> {
  const { data } = await apiRequest<TokenResponse>('/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  setSession(data.access_token, data.user)
  return data.user
}

export async function register(input: {
  business_name: string
  email: string
  full_name: string
  password: string
}): Promise<AuthUser> {
  const { data } = await apiRequest<TokenResponse>('/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  setSession(data.access_token, data.user)
  return data.user
}

async function refreshOnce(): Promise<boolean> {
  // A network failure here must NOT log the user out (offline ≠ expired session).
  try {
    const { data } = await apiRequest<TokenResponse>('/auth/refresh', {
      method: 'POST',
      headers: { 'X-SFA-Client': 'web' },
    })
    accessToken = data.access_token
    currentUser = data.user
    return true
  } catch (error) {
    if (error instanceof ApiError && error.code === 'REFRESH_RACE') return true
    // 401/403 from refresh: the cookie family is dead → real logout.
    // Any other error (network, 5xx, 429): keep the session; the next request retries.
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      notifyLogout()
      return false
    }
    return true
  }
}

/**
 * Single-flight refresh. Returns true when a usable access token exists
 * afterwards, false when the session is gone.
 */
export function refreshAccessToken(): Promise<boolean> {
  refreshPromise ??= refreshOnce().finally(() => {
    refreshPromise = null
  })
  return refreshPromise
}

/** Best-effort logout; the cookie is cleared server-side. */
export async function logout(): Promise<void> {
  try {
    await apiRequest('/auth/logout', {
      method: 'POST',
      headers: { 'X-SFA-Client': 'web' },
    })
  } finally {
    notifyLogout()
  }
}
