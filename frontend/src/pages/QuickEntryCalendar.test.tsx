/**
 * v0.7.2.10 regression: date clarifications in the assistant must render the
 * Jalali calendar (DateField), not the free-text box.
 *
 * Backend contract: preview.clarification_input === 'date' when the pending
 * question wants a date (e.g. «سررسید چک چه روزی است؟»). Picking a day sends
 * «۱۴۰۵/۰۹/۲۵» (what the backend date parser accepts) via onAnswer.
 */

import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { QuickEntryPage } from './QuickEntryPage'
import { renderApp } from '@/test/render'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function stubFetch(previewFor: (url: string) => unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      const body = previewFor(url)
      return Promise.resolve(new Response(JSON.stringify({ data: body, meta: {} })))
    }),
  )
}

const DATE_QUESTION_PREVIEW = {
  operation_id: '11111111-1111-1111-1111-111111111111',
  intent: 'create_cheque',
  status: 'needs_clarification',
  summary: 'ثبت چک ۲۰,۰۰۰,۰۰۰ تومان',
  amount_toman: 20000000,
  amount_rial: 200000000,
  occurred_on: null,
  occurred_on_jalali: null,
  party: null,
  account: null,
  to_account: null,
  category: null,
  direction: null,
  new_party_suggested: false,
  clarification_question: 'سررسید چک چه روزی است؟ تاریخ را از تقویم انتخاب کنید:',
  clarification_options: [],
  clarification_input: 'date',
  query_answer: null,
  query_sources: [],
  result: null,
  expires_at: null,
  created_at: null,
}

describe('QuickEntryPage — date clarification shows the Jalali calendar', () => {
  it('renders the calendar button instead of the text box when input is date', async () => {
    let answered: { answer: string } | null = null
    stubFetch((url) => {
      if (url.includes('/assistant/commands')) {
        return DATE_QUESTION_PREVIEW
      }
      if (url.includes('/answer')) {
        return { ...DATE_QUESTION_PREVIEW, status: 'awaiting_confirmation' }
      }
      return []
    })
    renderApp(<QuickEntryPage />, '/quick-entry')

    // send a command so the preview appears
    fireEvent.change(screen.getByPlaceholderText(/فرمان خود را بنویسید/), {
      target: { value: '۲۰ میلیون تومان چک ثبت کن' },
    })
    fireEvent.click(screen.getByRole('button', { name: /ارسال/ }))

    // the date question renders; the free-text answer box must be GONE…
    await waitFor(() =>
      expect(screen.getByText(/سررسید چک چه روزی است/)).toBeInTheDocument(),
    )
    expect(screen.queryByPlaceholderText('یا پاسخ خود را بنویسید…')).not.toBeInTheDocument()

    // …and the calendar button (from DateField) must be there
    const calBtn = await screen.findByRole('button', { name: 'انتخاب از تقویم' })
    expect(calBtn).toBeInTheDocument()

    // open the calendar and pick the 25th (rmdp days are spans, not buttons)
    fireEvent.click(calBtn)
    const dialog = screen.getByRole('dialog', { name: 'تقویم شمسی' })
    expect(dialog.parentElement).toBe(document.body)
    await waitFor(() => {
      expect(dialog.querySelectorAll('.rmdp-day').length).toBeGreaterThan(0)
    })
    const day25 = Array.from(dialog.querySelectorAll('.rmdp-day span')).find(
      (s) => s.textContent === '۲۵',
    )
    expect(day25).toBeTruthy()
    fireEvent.click(day25!.parentElement!)

    // a calendar-style Jalali date is answered (what the backend parses)
    await waitFor(() => {
      const calls = (fetch as ReturnType<typeof vi.fn>).mock.calls as Array<[string, RequestInit?]>
      const ans = calls.find(([u]) => String(u).includes('/answer'))
      expect(ans).toBeTruthy()
      answered = JSON.parse(String(ans?.[1]?.body)) as { answer: string }
    })
    expect(answered!.answer).toMatch(/^۱۴۰۵\/[۰-۹]{2}\/۲۵$/)
  })

  it('keeps the free-text box for ordinary (non-date) questions', async () => {
    stubFetch((url) => {
      if (url.includes('/assistant/commands')) {
        return {
          ...DATE_QUESTION_PREVIEW,
          clarification_input: 'text',
          clarification_question: 'این چک برای چه شخصی است؟',
        }
      }
      return []
    })
    renderApp(<QuickEntryPage />, '/quick-entry')
    fireEvent.change(screen.getByPlaceholderText(/فرمان خود را بنویسید/), {
      target: { value: 'چک ثبت کن' },
    })
    fireEvent.click(screen.getByRole('button', { name: /ارسال/ }))
    await waitFor(() =>
      expect(screen.getByPlaceholderText('یا پاسخ خود را بنویسید…')).toBeInTheDocument(),
    )
    expect(screen.queryByRole('button', { name: 'انتخاب از تقویم' })).not.toBeInTheDocument()
  })
})
