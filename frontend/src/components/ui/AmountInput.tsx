/**
 * Amount input: the user types Persian digits with separators; internally the
 * state stays an ASCII digit string; the committed value is integer rials via
 * BigInt (never float). Renders in the user's display unit.
 *
 * Contract (phase 4 guide):
 *  - same body ⇒ same key, changed body ⇒ new key, success ⇒ new key next time
 *  - rialToApi rejects non-integers; values outside 1..10^13 rial are refused
 */

import clsx from 'clsx'
import { forwardRef, useCallback, useEffect, useId, useState } from 'react'
import {
  formatToman,
  isAmountInRange,
  MAX_AMOUNT_RIAL,
  normalizeDigits,
  toPersianDigits,
} from '@/lib/format'

export interface AmountInputProps {
  /** Value in integer rials, or null while empty/invalid. */
  value: bigint | null
  onChange: (value: bigint | null) => void
  /** 'toman' | 'rial' — what the user is typing in. */
  unit: 'toman' | 'rial'
  invalid?: boolean
  ariaLabel?: string
  /** Ghost hint shown while the field is empty (e.g. «مثلاً ۵۰۰,۰۰۰»). */
  placeholder?: string
}

/** Only ASCII digits inside the component state. */
function display(text: string): string {
  const grouped = text.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return toPersianDigits(grouped)
}

/** Converts ASCII digit text (with separators) to integer rials by unit. BigInt only. */
function textToRial(text: string, unit: 'toman' | 'rial'): bigint | null {
  const cleaned = normalizeDigits(text).replace(/[\s,٬،]/g, '')
  if (!/^\d+$/.test(cleaned) || cleaned.length > 16) return null
  const base = BigInt(cleaned)
  return unit === 'toman' ? base * 10n : base
}

function rialToText(rial: bigint, unit: 'toman' | 'rial'): string {
  return unit === 'toman' ? (rial / 10n).toString() : rial.toString()
}

export const AmountInput = forwardRef<HTMLInputElement, AmountInputProps>(function AmountInput(
  { value, onChange, unit, invalid, ariaLabel = 'مبلغ', placeholder },
  ref,
) {
  // v0.7.2.9: forms initialize amount_rial with 0n; rendering that as a
  // literal «۰» made every amount box start with a pre-typed zero (and the
  // first keystroke became «۰۵۰…»). Treat 0n exactly like empty: the field
  // starts blank with a placeholder, and the form's own validation still
  // rejects a submit with no real amount.
  const [text, setText] = useState(() =>
    value === null || value === 0n ? '' : rialToText(value, unit),
  )
  const [unitState, setUnitState] = useState(unit)
  const errorId = useId()

  // Unit switch: re-derive the text from the rial value, not by string math.
  useEffect(() => {
    if (unitState === unit) return
    setUnitState(unit)
    setText(value === null || value === 0n ? '' : rialToText(value, unit))
  }, [unit, unitState, value])

  const handle = useCallback(
    (raw: string) => {
      const ascii = normalizeDigits(raw).replace(/[\s,٬،]/g, '')
      setText(ascii)
      if (ascii === '') {
        onChange(null)
        return
      }
      const rial = textToRial(ascii, unit)
      if (rial === null || !isAmountInRange(rial)) {
        onChange(null)
        return
      }
      onChange(rial)
    },
    [onChange, unit],
  )

  const overflow = (() => {
    if (text === '') return false
    const rial = textToRial(text, unit)
    return rial !== null && !isAmountInRange(rial)
  })()

  return (
    <div className="relative">
      <input
        ref={ref}
        inputMode="numeric"
        aria-label={ariaLabel}
        aria-describedby={overflow ? errorId : undefined}
        aria-invalid={invalid || overflow || undefined}
        value={display(text)}
        onChange={(event) => handle(event.target.value)}
        placeholder={placeholder ?? 'مثلاً ۵۰۰,۰۰۰'}
        className={clsx(
          'h-11 w-full rounded-control border bg-white px-3 text-start text-sm tabular-nums',
          'focus:outline-none focus:ring-2 focus:ring-primary-500/40',
          invalid || overflow ? 'border-expense-500' : 'border-surface-line',
        )}
        dir="ltr"
      />
      {overflow && (
        <p id={errorId} role="alert" className="mt-1 text-xs font-bold text-expense-500">
          حداکثر مبلغ مجاز {formatToman(MAX_AMOUNT_RIAL)} تومان است.
        </p>
      )}
    </div>
  )
})
