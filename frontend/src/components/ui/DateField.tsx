/**
 * Jalali date field (docs/adr/0005-jalali-dates.md).
 *
 * The user types یا picks a date in the Persian calendar; the component value
 * is always a Gregorian ISO string (what the API expects). Years are clamped to
 * 1350–1450, where our fixture arithmetic and react-date-object fully agree.
 *
 * Two entry paths:
 *  - text: typed `YYYY/MM/DD` (Persian or ASCII digits), validated against the
 *    fixture month lengths; out-of-range or impossible dates are rejected and
 *    the parent receives null.
 *  - picker: react-multi-date-picker with the Persian calendar, opened in a
 *    popover right below the field (the calendar button toggles it). Its
 *    DateObject is converted through jalaliToIso so the fixture stays the
 *    single source of truth.
 */

import clsx from 'clsx'
import { CalendarDays } from 'lucide-react'
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import * as RmdpModule from 'react-multi-date-picker'
import * as DateObjectModule from 'react-date-object'
import persian from 'react-date-object/calendars/persian'
import persian_fa from 'react-date-object/locales/persian_fa'
import { Field } from './Field'
import {
  formatJalaliInput,
  isoToJalali,
  jalaliToIso,
  JALALI_MAX_YEAR,
  JALALI_MIN_YEAR,
  parseJalaliInput,
} from '@/lib/jalali'

/**
 * react-multi-date-picker (and react-date-object) ship only CJS builds (no
 * "module"/"exports" fields). After Vite's esbuild pre-bundling, `import X
 * from "react-multi-date-picker"` resolves X to the CJS module namespace object
 * { DateObject, Calendar, default }, NOT the component — rendering that
 * crashes with "React.jsx: type is invalid … got: object" and leaves the
 * popover blank. unwrapDefault peels the extra wrapper layer so the same code
 * works under vite dev, vite build and vitest (jsdom).
 */
function unwrapDefault(mod: unknown): unknown {
  const candidate = (mod as { default?: unknown } | null)?.default ?? mod
  const nested = (candidate as { default?: unknown } | null)?.default
  return nested ?? candidate
}

/** v0.7.2.10: the bare Calendar (no popover) — always renders its days. */
const Calendar = (RmdpModule as unknown as { Calendar: (props: Record<string, unknown>) => JSX.Element })
  .Calendar

const DateObject = unwrapDefault(DateObjectModule) as new (
  options: Record<string, unknown>,
) => {
  year: number
  month: { number: number }
  day: number
}

export interface DateFieldProps {
  label: string
  /** Gregorian ISO `yyyy-mm-dd`, or null when empty. */
  value: string | null
  onChange: (iso: string | null) => void
  hint?: string
  required?: boolean
  /** Override the error shown; otherwise the field surfaces its own parse error. */
  error?: string
}

export function DateField({ label, value, onChange, hint, required, error }: DateFieldProps) {
  const [text, setText] = useState(() => initialText(value))
  // Adjust the displayed text when the parent pushes a new ISO value (picker
  // selection, form reset). The React "derived state" pattern — setting state
  // during render only when the incoming prop changed — avoids a sync setState
  // inside an effect and the cascading render it would cause.
  const [prevValue, setPrevValue] = useState(value)
  if (value !== prevValue) {
    setPrevValue(value)
    setText(initialText(value))
  }
  const [pickerOpen, setPickerOpen] = useState(false)
  const [touched, setTouched] = useState(false)
  const popoverRef = useRef<HTMLDivElement>(null)
  // v0.7.2.9: the calendar popover is portalled to <body> and positioned
  // against the input box. Inside Modal (overflow-y-auto panel) the old
  // absolute child was clipped by the panel's scroll box and could not rise
  // above the modal backdrop — on the cheque form the calendar looked
  // "not opening" at all.
  const inputWrapRef = useRef<HTMLDivElement>(null)
  const [popoverStyle, setPopoverStyle] = useState<{
    top: number
    left: number
    right?: number
  } | null>(null)
  const fieldId = useId()

  const parseError = (() => {
    if (text.trim() === '') return null
    const parsed = parseJalaliInput(text)
    if (!parsed) return 'تاریخ را به شکل ۱۴۰۵/۰۹/۲۵ وارد کنید.'
    const [jy, jm, jd] = parsed
    if (jy < JALALI_MIN_YEAR || jy > JALALI_MAX_YEAR) {
      return `سال باید بین ${JALALI_MIN_YEAR} تا ${JALALI_MAX_YEAR} باشد.`
    }
    if (jalaliToIso(jy, jm, jd) === null) return 'این تاریخ معتبر نیست.'
    return null
  })()

  const showError = error ?? (touched ? parseError : null)

  const commitText = useCallback(
    (raw: string) => {
      const parsed = parseJalaliInput(raw)
      if (!parsed) {
        onChange(null)
        return
      }
      const iso = jalaliToIso(parsed[0], parsed[1], parsed[2])
      onChange(iso)
    },
    [onChange],
  )

  const handlePickerChange = useCallback(
    (selected: unknown) => {
      // react-multi-date-picker hands back a DateObject (or array/undefined).
      const obj = Array.isArray(selected) ? selected[0] : selected
      const year = (obj as { year?: number } | null)?.year
      const month = (obj as { month?: { number?: number } } | null)?.month?.number
      const day = (obj as { day?: number } | null)?.day
      if (typeof year === 'number' && typeof month === 'number' && typeof day === 'number') {
        if (year >= JALALI_MIN_YEAR && year <= JALALI_MAX_YEAR) {
          const iso = jalaliToIso(year, month, day)
          if (iso) onChange(iso)
        }
      }
      setPickerOpen(false)
    },
    [onChange],
  )

  // Close the picker popover on outside click / Esc.
  useEffect(() => {
    if (!pickerOpen) return
    const onPointer = (event: PointerEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setPickerOpen(false)
      }
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setPickerOpen(false)
    }
    document.addEventListener('pointerdown', onPointer)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      document.removeEventListener('keydown', onKey)
    }
  }, [pickerOpen])

  // Position the portalled popover below the input, flipping above when the
  // viewport would cut it off. Recomputed on open, scroll and resize.
  const positionPopover = useCallback(() => {
    const wrap = inputWrapRef.current
    if (!wrap) return
    const rect = wrap.getBoundingClientRect()
    const POPOVER_H = 360 // ~ calendar height incl. padding; flip threshold
    const flip = rect.bottom + POPOVER_H > window.innerHeight
    const top = flip ? Math.max(rect.top - POPOVER_H, 8) : rect.bottom + 6
    setPopoverStyle({ top, left: rect.left })
  }, [])

  useLayoutEffect(() => {
    if (!pickerOpen) return
    positionPopover()
    window.addEventListener('resize', positionPopover)
    window.addEventListener('scroll', positionPopover, true)
    return () => {
      window.removeEventListener('resize', positionPopover)
      window.removeEventListener('scroll', positionPopover, true)
    }
  }, [pickerOpen, positionPopover])

  const pickerValue = (() => {
    if (!value) return undefined
    const [jy, jm, jd] = isoToJalali(value) ?? [0, 0, 0]
    if (!jy) return undefined
    return new DateObject({ year: jy, month: jm, day: jd, calendar: persian, locale: persian_fa })
  })()

  return (
    <Field
      label={label}
      htmlFor={fieldId}
      hint={hint}
      error={showError ?? undefined}
      required={required}
    >
      <div className="relative" ref={inputWrapRef}>
        <input
          id={fieldId}
          inputMode="numeric"
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            commitText(event.target.value)
          }}
          onBlur={() => setTouched(true)}
          placeholder="۱۴۰۵/۰۹/۲۵"
          dir="ltr"
          aria-invalid={showError ? true : undefined}
          className={clsx(
            // h-11 + pe-12 keeps the calendar icon clear of the digits; text-end
            // pins the date to the start of the RTL field (right side), so the
            // value never slides under the icon on the left.
            'h-11 w-full rounded-control border bg-white px-3 pe-12 text-end text-sm tabular-nums',
            'placeholder:text-ink-400 focus:outline-none focus:ring-2 focus:ring-primary-500/40',
            showError ? 'border-expense-500' : 'border-surface-line',
          )}
        />
        <button
          type="button"
          onClick={() => setPickerOpen((open) => !open)}
          aria-label="انتخاب از تقویم"
          aria-expanded={pickerOpen}
          className="absolute inset-y-0 end-0 flex w-12 items-center justify-center text-ink-500 hover:text-primary-600"
        >
          <CalendarDays className="size-5" aria-hidden />
        </button>
      </div>
      {/* v0.7.2.9: portalled above everything (z-[60] > modal z-50), so the
          calendar is never clipped by the modal's scroll container.
          v0.7.2.10: render the Calendar component DIRECTLY (no popover
          machinery) — rmdp keeps its popover visibility:hidden until an
          internal state flips, and the old render-trigger passed a no-op
          openCalendar, so the calendar "never opened" (user report on the
          cheque form). A plain <Calendar> always renders its days. */}
      {pickerOpen &&
        popoverStyle &&
        createPortal(
          <div
            ref={popoverRef}
            role="dialog"
            aria-label="تقویم شمسی"
            dir="rtl"
            style={{ top: popoverStyle.top, left: popoverStyle.left }}
            className="rmdp-anchor fixed z-[60] rounded-card bg-white p-2 shadow-card"
          >
            <Calendar
              value={pickerValue}
              onChange={handlePickerChange as never}
              calendar={persian as never}
              locale={persian_fa as never}
            />
          </div>,
          document.body,
        )}
    </Field>
  )
}

function initialText(value: string | null): string {
  if (!value) return ''
  const parsed = isoToJalali(value)
  if (!parsed) return ''
  return formatJalaliInput(parsed[0], parsed[1], parsed[2])
}
