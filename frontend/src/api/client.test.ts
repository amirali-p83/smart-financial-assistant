import { ApiError, apiRequest } from './client'

function mockFetch(response: Response | Error) {
  const fn = vi.fn(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  )
  vi.stubGlobal('fetch', fn)
  return fn
}

function json(body: unknown, init: ResponseInit = {}) {
  return new Response(JSON.stringify(body), {
    headers: {
      'Content-Type': 'application/json',
      'X-Request-ID': 'hdr-request-id',
      ...init.headers,
    },
    ...init,
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('apiRequest', () => {
  it('returns data and request id from the success envelope', async () => {
    const fetchMock = mockFetch(json({ data: { status: 'ok' }, meta: { request_id: 'x' } }))
    const result = await apiRequest<{ status: string }>('/health/live')
    expect(result).toEqual({ data: { status: 'ok' }, requestId: 'hdr-request-id' })
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/health/live',
      expect.objectContaining({ credentials: 'include' }),
    )
  })

  it('maps the error envelope to ApiError', async () => {
    mockFetch(
      json(
        {
          error: {
            code: 'SERVICE_UNAVAILABLE',
            message: 'سرویس موقتاً در دسترس نیست.',
            details: [{ component: 'redis', status: 'down' }, 'junk'],
            request_id: 'rid-1',
          },
        },
        { status: 503 },
      ),
    )
    const error = await apiRequest('/health/ready').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 503,
      code: 'SERVICE_UNAVAILABLE',
      requestId: 'rid-1',
      details: [{ component: 'redis', status: 'down' }],
    })
  })

  it('reports a network failure with status 0', async () => {
    mockFetch(new TypeError('Failed to fetch'))
    await expect(apiRequest('/x')).rejects.toMatchObject({ status: 0, code: 'NETWORK_ERROR' })
  })

  it('handles a non-JSON error body (e.g. proxy error page)', async () => {
    mockFetch(
      new Response('<html>Bad gateway</html>', { status: 502, headers: { 'X-Request-ID': 'p1' } }),
    )
    await expect(apiRequest('/x')).rejects.toMatchObject({
      status: 502,
      code: 'HTTP_ERROR',
      requestId: 'p1',
    })
  })

  it('rejects a 200 response that is not an envelope', async () => {
    mockFetch(json({ hello: 'world' }))
    await expect(apiRequest('/x')).rejects.toMatchObject({ code: 'INVALID_RESPONSE' })
  })
})
