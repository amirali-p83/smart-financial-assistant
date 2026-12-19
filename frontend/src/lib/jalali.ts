/**
 * Jalali calendar helpers for the UI.
 *
 * react-date-object (behind react-multi-date-picker) disagrees with jdatetime
 * (the backend truth) by one day in a few edge months (1309/1342/1474 — see
 * docs/adr/0005-jalali-dates.md). The UI therefore only accepts years 1350–1450,
 * where exhaustive comparison against the generated fixture
 * (jalali.fixtures.json, produced by backend/scripts/gen_jalali_fixtures.py)
 * shows full agreement.
 */

import fixtures from './jalali.fixtures.json'

export const JALALI_MIN_YEAR = 1350
export const JALALI_MAX_YEAR = 1450

const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹'

export function toPersianDigits(input: string): string {
  return input.replace(/\d/g, (digit) => PERSIAN_DIGITS[Number(digit)] ?? digit)
}

export function toAsciiDigits(input: string): string {
  return input
    .replace(/[۰-۹]/g, (ch) => String(ch.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (ch) => String(ch.charCodeAt(0) - 0x0660))
}

interface FixturePayload {
  source: string
  months: Record<string, { first: string; days: number }>
}

const fixture = fixtures as FixturePayload

/**
 * Gregorian ISO date (yyyy-mm-dd) → [jy, jm, jd] using the fixture arithmetic
 * (month lengths), exact within 1350–1450.
 */
export function isoToJalali(iso: string): [number, number, number] | null {
  if (!/^(\d{4})-(\d{2})-(\d{2})$/.test(iso)) return null
  // Walk from 1350-01-01: find the year by summing month lengths.
  let jy = JALALI_MIN_YEAR
  const cursor = fixtureEntry(jy, 1).first
  if (isoLess(iso, cursor)) return null
  for (;;) {
    const nextYearStart = fixtureEntry(jy + 1, 1).first
    if (isoLess(iso, nextYearStart)) break
    jy += 1
    if (jy > JALALI_MAX_YEAR) return null
  }
  // Find the month inside the year.
  let jm = 1
  for (;;) {
    const nextMonth = jm < 12 ? fixtureEntry(jy, jm + 1).first : fixtureEntry(jy + 1, 1).first
    if (isoLess(iso, nextMonth)) break
    jm += 1
    if (jm > 12) return null
  }
  const first = fixtureEntry(jy, jm).first
  const jd = isoDiff(first, iso) + 1
  return [jy, jm, jd]
}

/** [jy, jm, jd] → Gregorian ISO date; null when out of the accepted range. */
export function jalaliToIso(jy: number, jm: number, jd: number): string | null {
  if (jy < JALALI_MIN_YEAR || jy > JALALI_MAX_YEAR) return null
  if (jm < 1 || jm > 12 || jd < 1) return null
  const entry = fixtureEntry(jy, jm)
  if (jd > entry.days) return null
  return isoAdd(entry.first, jd - 1)
}

/** Parses "۱۴۰۵/۰۹/۲۵" (Persian or ASCII digits) into [jy, jm, jd]. */
export function parseJalaliInput(text: string): [number, number, number] | null {
  const cleaned = toAsciiDigits(text).replace(/[^\d]/g, '/')
  const match = /^(\d{4})\/(\d{1,2})\/(\d{1,2})$/.exec(cleaned)
  if (!match) return null
  const jy = Number(match[1])
  const jm = Number(match[2])
  const jd = Number(match[3])
  if (jy < JALALI_MIN_YEAR || jy > JALALI_MAX_YEAR) return null
  return [jy, jm, jd]
}

export function formatJalaliInput(jy: number, jm: number, jd: number): string {
  return toPersianDigits(`${jy}/${String(jm).padStart(2, '0')}/${String(jd).padStart(2, '0')}`)
}

/** Days in a Jalali month within the accepted range. */
export function jalaliMonthLength(jy: number, jm: number): number | null {
  if (jy < JALALI_MIN_YEAR || jy > JALALI_MAX_YEAR || jm < 1 || jm > 12) return null
  return fixtureEntry(jy, jm).days
}

function fixtureEntry(jy: number, jm: number): { first: string; days: number } {
  const key = `${String(jy).padStart(4, '0')}-${String(jm).padStart(2, '0')}`
  const entry = fixture.months[key]
  if (!entry) throw new RangeError(`fixture missing month ${key}`)
  return entry
}

/** True when a < b in ISO yyyy-mm-dd order. */
function isoLess(a: string, b: string): boolean {
  return a < b
}

/** ISO date + n days → ISO date (UTC arithmetic, no DST surprises). */
function isoAdd(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y!, m! - 1, d!) + days * 86_400_000).toISOString().slice(0, 10)
}

/** Whole days from a to b (b >= a). */
function isoDiff(a: string, b: string): number {
  const [ay, am, ad] = a.split('-').map(Number)
  const [by, bm, bd] = b.split('-').map(Number)
  return Math.round((Date.UTC(by!, bm! - 1, bd!) - Date.UTC(ay!, am! - 1, ad!)) / 86_400_000)
}
