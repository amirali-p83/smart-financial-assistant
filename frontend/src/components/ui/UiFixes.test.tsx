/**
 * Unit regressions (v0.7.2.9) for the four UI fixes:
 *  1. AmountInput renders 0n as EMPTY with a placeholder (no pre-typed «۰»).
 *  3. DateField's calendar popover renders through a body portal (works
 *     inside Modal) and closes on outside click.
 */

import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AmountInput } from './AmountInput'
import { DateField } from './DateField'
import { renderApp } from '@/test/render'

afterEach(cleanup)

describe('AmountInput — no pre-typed zero (v0.7.2.9)', () => {
  it('shows the placeholder, not «۰», when the form value is 0n', () => {
    renderApp(<AmountInput value={0n} onChange={() => {}} unit="toman" />)
    const input = screen.getByLabelText('مبلغ') as HTMLInputElement
    expect(input.value).toBe('')
    expect(input.placeholder).not.toBe('')
  })

  it('typing produces the number without a leading zero', async () => {
    const user = userEvent.setup()
    let committed: bigint | null = null
    renderApp(<AmountInput value={0n} onChange={(v) => (committed = v)} unit="toman" />)
    await user.type(screen.getByLabelText('مبلغ'), '۵۰۰')
    expect(committed).toBe(5000n) // toman → rial
    expect((screen.getByLabelText('مبلغ') as HTMLInputElement).value).toContain('۵۰۰')
  })

  it('still renders a real non-zero value (edit mode)', () => {
    renderApp(<AmountInput value={250000n} onChange={() => {}} unit="rial" />)
    expect((screen.getByLabelText('مبلغ') as HTMLInputElement).value).not.toBe('')
  })
})

describe('DateField — portalled calendar popover (v0.7.2.9)', () => {
  // fireEvent (not userEvent): the outside-click listener registers on
  // document during the same pointer sequence userEvent performs, which
  // would immediately close the popover it just opened.
  it('renders the picker in a body-level portal above modal stacking', () => {
    renderApp(<DateField label="تاریخ سررسید" value={null} onChange={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'انتخاب از تقویم' }))
    const dialog = screen.getByRole('dialog', { name: 'تقویم شمسی' })
    // portalled to <body>, not inside the field's wrapper
    expect(dialog.parentElement).toBe(document.body)
    // above the modal layer (z-50): z-[60]
    expect(dialog.className).toContain('z-[60]')
  })

  it('closes the picker on outside click', () => {
    renderApp(
      <div>
        <DateField label="تاریخ سررسید" value={null} onChange={() => {}} />
        <button type="button">outside</button>
      </div>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'انتخاب از تقویم' }))
    expect(screen.getByRole('dialog', { name: 'تقویم شمسی' })).toBeInTheDocument()
    fireEvent.pointerDown(document.body)
    fireEvent.click(screen.getByText('outside'))
    waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'تقویم شمسی' })).not.toBeInTheDocument(),
    )
  })
})
