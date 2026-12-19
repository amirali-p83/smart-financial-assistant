/**
 * E2E regression (v0.7.2.9): the mobile voice FAB's «ادامه در دستیار» button.
 *
 * User report: after hold-to-record on the bottom bar and a successful
 * transcription, tapping «ادامه در دستیار» navigated to /quick-entry but
 * NOTHING happened — the command was never parsed.
 *
 * The flow under test (real routing, real QuickEntryPage, mocked network):
 *   HoldMicFab transcript card → «ادامه در دستیار»
 *     → navigate('/quick-entry', { state: { voiceText } })
 *     → QuickEntryPage useEffect → useParseCommand POST /assistant/commands
 *     → preview card renders.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, within, fireEvent, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider } from '@/auth/AuthProvider'
import { ToastProvider } from '@/components/ui/Toast'
import { ProProvider } from '@/pro/ProProvider'
import { setSession, type AuthUser } from '@/api/session'
import { App } from '@/App'

const TEST_USER: AuthUser = {
  id: '00000000-0000-0000-0000-000000000001',
  email: 'test@example.com',
  full_name: 'کاربر آزمایشی',
  business_name: 'کسب‌وکار آزمایشی',
}

function renderFullApp(startRoute: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  setSession('test-access-token', TEST_USER)
  // v0.7.3: these tests exercise the assistant itself, so the symbolic Pro
  // flag is active — otherwise /quick-entry renders the paywall lock screen.
  localStorage.setItem('sfa.pro.active', '1')
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ProProvider>
          <ToastProvider>
            <MemoryRouter initialEntries={[startRoute]}>
              <Routes>
                <Route path="*" element={<App />} />
              </Routes>
            </MemoryRouter>
          </ToastProvider>
        </ProProvider>
      </AuthProvider>
    </QueryClientProvider>,
  )
}

class FakeMediaRecorder {
  static instances: FakeMediaRecorder[] = []
  static isTypeSupported = vi.fn(() => true)
  state = 'inactive'
  emitSize = 400
  ondataavailable: ((e: { data: Blob }) => void) | null = null
  onstop: (() => void) | null = null
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    queueMicrotask(() => {
      this.ondataavailable?.({ data: new Blob(['x'.repeat(this.emitSize)]) })
      this.onstop?.()
    })
  }
}

const getUserMediaMock = vi.fn()

beforeEach(() => {
  FakeMediaRecorder.instances = []
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder)
  Object.defineProperty(navigator, 'mediaDevices', {
    value: { getUserMedia: getUserMediaMock },
    configurable: true,
  })
  getUserMediaMock.mockReset().mockResolvedValue({ getTracks: () => [] })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.removeItem('sfa.pro.active')
})

describe('ادامه در دستیار — voice FAB → quick-entry parse', () => {
  it('parses the transcript automatically after tapping the continue button', async () => {
    // fetch stub goes INSIDE the test (a beforeEach stub was being replaced
    // during the app's startup queries, leaving transcribe pending forever).
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/assistant/transcribe')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ data: { text: 'هزینه برق ۳۵۰ هزار تومان', language: 'fa' }, meta: {} }),
          ),
        )
      }
      if (url.includes('/assistant/commands')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              data: {
                operation_id: 'op-1',
                intent: 'create_expense',
                status: 'awaiting_confirmation',
                summary: 'ثبت هزینه ۳۵۰,۰۰۰ تومان',
                clarification_question: null,
                clarification_options: [],
                query_answer: null,
                query_sources: [],
              },
              meta: {},
            }),
          ),
        )
      }
      return Promise.resolve(new Response(JSON.stringify({ data: [], meta: {} })))
    })
    vi.stubGlobal('fetch', fetchMock)

    renderFullApp('/')

    // hold the bottom-bar FAB long enough to record (not the in-page recorder)
    const bottom = screen.getByRole('navigation', { name: 'ناوبری پایین' })
    const fab = within(bottom).getByRole('button', { name: /ضبط صدا/ })
    fireEvent.pointerDown(fab)
    // wait past TAP_MS (300) so beginRecording runs, plus slack for the
    // getUserMedia promise to resolve and the recorder to actually start.
    await new Promise((r) => setTimeout(r, 700))
    fireEvent.pointerUp(fab)
    await new Promise((r) => setTimeout(r, 300))

    // transcript card appears
    await waitFor(() => expect(screen.getByText('متن شنیده‌شده:')).toBeInTheDocument())

    // tap «ادامه در دستیار»
    fireEvent.click(screen.getByRole('button', { name: 'ادامه در دستیار' }))

    // THE FIX: QuickEntryPage must appear AND auto-parse the voice text —
    // the awaiting-confirmation preview proves the parse round-trip happened.
    await waitFor(() => {
      expect(screen.getByText(/ثبت هزینه ۳۵۰,۰۰۰ تومان/)).toBeInTheDocument()
    }, { timeout: 3000 })
  })

  it('works when the user is ALREADY on the assistant page (second voice note)', async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/assistant/transcribe')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({ data: { text: 'درآمد ۲ میلیون فروش', language: 'fa' }, meta: {} }),
          ),
        )
      }
      if (url.includes('/assistant/commands')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              data: {
                operation_id: 'op-2',
                intent: 'create_income',
                status: 'awaiting_confirmation',
                summary: 'ثبت درآمد ۲,۰۰۰,۰۰۰ تومان',
                clarification_question: null,
                clarification_options: [],
                query_answer: null,
                query_sources: [],
              },
              meta: {},
            }),
          ),
        )
      }
      return Promise.resolve(new Response(JSON.stringify({ data: [], meta: {} })))
    })
    vi.stubGlobal('fetch', fetchMock)

    // user already sits on /quick-entry (e.g. after the first voice command)
    renderFullApp('/quick-entry')
    const bottom = screen.getByRole('navigation', { name: 'ناوبری پایین' })
    const fab = within(bottom).getByRole('button', { name: /ضبط صدا/ })
    fireEvent.pointerDown(fab)
    await new Promise((r) => setTimeout(r, 700))
    fireEvent.pointerUp(fab)
    await waitFor(() => expect(screen.getByText('متن شنیده‌شده:')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: 'ادامه در دستیار' }))

    // same route — the page must still parse the new transcript.
    await waitFor(() => {
      expect(screen.getByText(/ثبت درآمد ۲,۰۰۰,۰۰۰ تومان/)).toBeInTheDocument()
    }, { timeout: 3000 })
  })

  it('parses a SECOND voice note too (the old one-shot guard blocked it)', async () => {
    let n = 0
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      if (url.includes('/assistant/transcribe')) {
        n += 1
        return Promise.resolve(
          new Response(
            JSON.stringify({
              data: { text: n === 1 ? 'هزینه برق ۳۵۰ هزار تومان' : 'درآمد ۲ میلیون فروش', language: 'fa' },
              meta: {},
            }),
          ),
        )
      }
      if (url.includes('/assistant/commands')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              data: {
                operation_id: `op-${n}`,
                intent: n === 1 ? 'create_expense' : 'create_income',
                status: 'awaiting_confirmation',
                summary:
                  n === 1 ? 'ثبت هزینه ۳۵۰,۰۰۰ تومان' : 'ثبت درآمد ۲,۰۰۰,۰۰۰ تومان',
                clarification_question: null,
                clarification_options: [],
                query_answer: null,
                query_sources: [],
              },
              meta: {},
            }),
          ),
        )
      }
      return Promise.resolve(new Response(JSON.stringify({ data: [], meta: {} })))
    })
    vi.stubGlobal('fetch', fetchMock)

    renderFullApp('/')
    const bottom = screen.getByRole('navigation', { name: 'ناوبری پایین' })
    const fab = within(bottom).getByRole('button', { name: /ضبط صدا/ })

    // first voice note
    fireEvent.pointerDown(fab)
    await new Promise((r) => setTimeout(r, 700))
    fireEvent.pointerUp(fab)
    await waitFor(() => expect(screen.getByText('متن شنیده‌شده:')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'ادامه در دستیار' }))
    await waitFor(() =>
      expect(screen.getByText(/ثبت هزینه ۳۵۰,۰۰۰ تومان/)).toBeInTheDocument(),
    )

    // second voice note — the old consumedVoiceRef guard ignored this one
    fireEvent.pointerDown(fab)
    await new Promise((r) => setTimeout(r, 700))
    fireEvent.pointerUp(fab)
    await waitFor(() => expect(screen.getByText('متن شنیده‌شده:')).toBeInTheDocument())
    fireEvent.click(screen.getByRole('button', { name: 'ادامه در دستیار' }))
    await waitFor(
      () => expect(screen.getByText(/ثبت درآمد ۲,۰۰۰,۰۰۰ تومان/)).toBeInTheDocument(),
      { timeout: 3000 },
    )
  })
})
