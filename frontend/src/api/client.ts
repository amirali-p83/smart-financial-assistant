/** Thin fetch wrapper that understands the API envelopes (docs/05-api-contract.md §5.1). */

import { getAccessToken, onLogout, refreshAccessToken } from './session'

export const API_BASE = '/api/v1'

export interface ApiErrorDetail {
  field?: string
  issue?: string
  component?: string
  status?: string
  [key: string]: unknown
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorDetail[] = [],
    readonly requestId: string | null = null,
    readonly retryAfterSeconds: number | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface ApiSuccess<T> {
  data: T
  requestId: string | null
}

export interface PageMeta {
  request_id: string | null
  page: number | null
  page_size: number | null
  total: number | null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function readError(body: unknown): {
  code?: string
  message?: string
  details: ApiErrorDetail[]
  requestId?: string
} {
  const error = isRecord(body) ? body.error : undefined
  if (!isRecord(error)) return { details: [] }
  return {
    code: typeof error.code === 'string' ? error.code : undefined,
    message: typeof error.message === 'string' ? error.message : undefined,
    details: Array.isArray(error.details)
      ? (error.details.filter(isRecord) as ApiErrorDetail[])
      : [],
    requestId: typeof error.request_id === 'string' ? error.request_id : undefined,
  }
}

// Session expiry is broadcast once per logout, regardless of how many in-flight
// requests observe it. Registered lazily to avoid an import cycle at module load.
let logoutHookInstalled = false
function ensureLogoutHook(): void {
  if (logoutHookInstalled) return
  logoutHookInstalled = true
  onLogout(() => {
    /* the AuthProvider also subscribes; nothing else to do here */
  })
}

/** One retry after 401 TOKEN_EXPIRED, then a single-flight refresh, then replay. */
async function performRequest<T>(path: string, init: RequestInit): Promise<ApiSuccess<T>> {
  const headers = new Headers(init.headers)
  headers.set('Accept', 'application/json')
  const token = getAccessToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      credentials: 'include',
      ...init,
      headers,
    })
  } catch {
    // Offline is not a session problem: surface it without clearing the session.
    throw new ApiError(
      0,
      'NETWORK_ERROR',
      'ارتباط با سرور برقرار نشد. اتصال اینترنت را بررسی کنید.',
    )
  }

  // TOKEN_EXPIRED only (a bare 401 without that code is a real permission denial).
  if (response.status === 401) {
    const body: unknown = await response.json().catch(() => null)
    const code = readError(body).code
    if (code === 'TOKEN_EXPIRED' && !isAuthPath(path)) {
      const refreshed = await refreshAccessToken()
      if (refreshed) return performRequest<T>(path, init)
    }
  }

  let body: unknown = null
  try {
    body = await response.json()
  } catch {
    // Non-JSON body: handled below.
  }
  const headerRequestId = response.headers.get('X-Request-ID')

  if (!response.ok) {
    const error = readError(body)
    const retryAfterHeader = response.headers.get('Retry-After')
    const retryAfterSeconds = retryAfterHeader ? Number(retryAfterHeader) : null
    throw new ApiError(
      response.status,
      error.code ?? 'HTTP_ERROR',
      error.message ?? 'درخواست ناموفق بود.',
      error.details,
      error.requestId ?? headerRequestId,
      Number.isFinite(retryAfterSeconds) ? retryAfterSeconds : null,
    )
  }
  if (!isRecord(body) || !('data' in body)) {
    throw new ApiError(
      response.status,
      'INVALID_RESPONSE',
      'پاسخ سرور قابل فهم نیست.',
      [],
      headerRequestId,
    )
  }
  return { data: body.data as T, requestId: headerRequestId }
}

function isAuthPath(path: string): boolean {
  return path === '/auth/login' || path === '/auth/register' || path === '/auth/refresh'
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<ApiSuccess<T>> {
  ensureLogoutHook()
  return performRequest<T>(path, init)
}

/** List endpoints return `{data: T[], meta: PageMeta}`; unwraps the page envelope. */
export async function apiListRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<ApiSuccess<T[]>> {
  const result = await apiRequest<T[]>(path, init)
  return result
}
