/**
 * Tests for HoldMicFab — the bottom-bar press-and-hold mic.
 *
 * MediaRecorder and getUserMedia are faked and the transcribe mutation is
 * mocked, so nothing touches the network or a real mic. Real timers are kept
 * (the 300ms tap threshold elapses naturally, which keeps RTL's waitFor
 * simple); the hold tests wait ~300ms past the recording start so the
 * MIN_DURATION_MS guard does not kick in.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { HoldMicFab } from './HoldMicFab'
import { renderApp } from '@/test/render'

const { mutateMock } = vi.hoisted(() => ({ mutateMock: vi.fn() }))
vi.mock('@/api/assistant', () => ({ useTranscribe: () => ({ mutate: mutateMock }) }))

class FakeMediaRecorder {
  static instances: FakeMediaRecorder[] = []
  static isTypeSupported = vi.fn(() => true)
  state = 'inactive'
  emitSize = 4096
  ondataavailable: ((e: { data: { size: number } }) => void) | null = null
  onstop: (() => void) | null = null
  /** Kept for parity with the real recorder's shape (constructor takes a stream). */
  stream: unknown
  constructor(stream: unknown) {
    this.stream = stream
    FakeMediaRecorder.instances.push(this)
  }
  start() {
    this.state = 'recording'
  }
  stop() {
    this.state = 'inactive'
    // real ondataavailable events carry a Blob — emit one so the component's
    // new Blob(chunks) wrapper measures the intended size (not "[object Object]")
    queueMicrotask(() => {
      this.ondataavailable?.({ data: new Blob(['x'.repeat(Math.max(this.emitSize, 0))]) })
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
  mutateMock.mockReset()
  // v0.7.4: these tests exercise the recorder behaviour, which is Pro-only
  // now (non-Pro gets a checkout link instead of the mic button).
  localStorage.setItem('sfa.pro.active', '1')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.removeItem('sfa.pro.active')
})

function renderFab() {
  return renderApp(
    <Routes>
      <Route path="/quick-entry" element={<div>QUICK_ENTRY_PAGE</div>} />
      <Route path="*" element={<HoldMicFab />} />
    </Routes>,
  )
}

// the label changes with the phase (idle/recording/transcribing) — match them all
const fab = () => screen.getByRole('button', { name: /ضبط صدا|در حال/ })

describe('HoldMicFab', () => {
  it('quick tap navigates to /quick-entry without touching the microphone', async () => {
    renderFab()
    fireEvent.pointerDown(fab())
    fireEvent.pointerUp(fab())
    await waitFor(() => expect(screen.getByText('QUICK_ENTRY_PAGE')).toBeInTheDocument())
    expect(getUserMediaMock).not.toHaveBeenCalled()
  })

  it('hold records; release shows a toast-style transcript card with a continue action', async () => {
    mutateMock.mockImplementation((_blob: Blob, opts: { onSuccess: (d: unknown) => void }) =>
      opts.onSuccess({ text: 'هزینه برق ۳۵۰', language: 'fa' }),
    )
    renderFab()
    fireEvent.pointerDown(fab())
    // wait for the tap threshold to pass and recording to actually start
    await waitFor(() => expect(fab().getAttribute('aria-label')).toContain('در حال ضبط'))
    await new Promise((r) => setTimeout(r, 300)) // exceed MIN_DURATION_MS
    fireEvent.pointerUp(fab())
    await waitFor(() => expect(screen.getByText('متن شنیده‌شده:')).toBeInTheDocument())
    expect(screen.getByText('هزینه برق ۳۵۰')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'ادامه در دستیار' }))
    await waitFor(() => expect(screen.getByText('QUICK_ENTRY_PAGE')).toBeInTheDocument())
  })

  it('a recording too short to carry audio shows the error card', async () => {
    renderFab()
    fireEvent.pointerDown(fab())
    await waitFor(() => expect(fab().getAttribute('aria-label')).toContain('در حال ضبط'))
    const rec = FakeMediaRecorder.instances[0]
    if (!rec) throw new Error('recorder instance missing')
    rec.emitSize = 10
    fireEvent.pointerUp(fab())
    await waitFor(() => expect(screen.getByText(/ضبط خیلی کوتاه بود/)).toBeInTheDocument())
  })

  it('mic permission failure shows the permission error card', async () => {
    getUserMediaMock.mockRejectedValue(new Error('denied'))
    renderFab()
    fireEvent.pointerDown(fab())
    await waitFor(() =>
      expect(screen.getByText(/دسترسی به میکروفون ممکن نیست/)).toBeInTheDocument(),
    )
  })
})
