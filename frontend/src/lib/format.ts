/**
 * Formatting & parsing helpers.
 *
 * Money rules (docs/04-financial-rules.md, R-01/R-02): amounts are integer RIALS held as
 * `bigint`. Floating point is never used. 1 toman = 10 rial.
 */

const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹'
const RIAL_PER_TOMAN = 10n

/** Hard limits, mirroring the database CHECK constraint (1 … 10^13 rial). */
export const MIN_AMOUNT_RIAL = 1n
export const MAX_AMOUNT_RIAL = 10n ** 13n

/**
 * Converts an amount received from the API (a JSON number of rials) to `bigint`.
 * The API guarantees integers up to 10^13, far below Number.MAX_SAFE_INTEGER; anything else
 * means a contract violation and must never be shown as money.
 */
export function rialFromApi(value: number): bigint {
  if (!Number.isSafeInteger(value)) {
    throw new RangeError('API amount is not a safe integer')
  }
  return BigInt(value)
}

export function toPersianDigits(input: string): string {
  return input.replace(/\d/g, (digit) => PERSIAN_DIGITS[Number(digit)] ?? digit)
}

/** Converts Persian (۰-۹) and Arabic-Indic (٠-٩) digits to ASCII digits. */
export function normalizeDigits(input: string): string {
  return input
    .replace(/[۰-۹]/g, (ch) => String(ch.charCodeAt(0) - 0x06f0))
    .replace(/[٠-٩]/g, (ch) => String(ch.charCodeAt(0) - 0x0660))
}

function groupThousands(digits: string): string {
  return digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/**
 * Formats integer rials as a toman amount with Persian digits, e.g. 200000000n → "۲۰,۰۰۰,۰۰۰".
 * An amount that is not a whole number of tomans shows one decimal digit ("۱۲٫۳").
 * The unit label ("تومان") is added by the caller.
 */
export function formatToman(rial: bigint): string {
  const negative = rial < 0n
  const abs = negative ? -rial : rial
  const whole = abs / RIAL_PER_TOMAN
  const rest = abs % RIAL_PER_TOMAN
  const text = groupThousands(whole.toString()) + (rest === 0n ? '' : `٫${rest.toString()}`)
  return toPersianDigits(negative ? `−${text}` : text)
}

/**
 * Parses what a user typed as a toman amount into integer rials.
 * Accepts Persian/Arabic/ASCII digits and thousands separators. Returns null for anything
 * that is not a plain non-negative integer (decimals, signs, letters, empty text).
 */
export function parseTomanToRial(text: string): bigint | null {
  const cleaned = normalizeDigits(text).replace(/[\s,٬،]/g, '')
  if (!/^\d+$/.test(cleaned) || cleaned.length > 16) return null
  return BigInt(cleaned) * RIAL_PER_TOMAN
}

export function isAmountInRange(rial: bigint): boolean {
  return rial >= MIN_AMOUNT_RIAL && rial <= MAX_AMOUNT_RIAL
}

const TEHRAN = 'Asia/Tehran'
const jalaliLongFormat = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
  timeZone: TEHRAN,
})
const jalaliNumericFormat = new Intl.DateTimeFormat('fa-IR-u-ca-persian', {
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  timeZone: TEHRAN,
})

/**
 * "یکشنبه ۳ آبان ۱۴۰۵" (Tehran calendar day).
 * The order of the parts is fixed here (weekday day month year) instead of relying on the
 * browser's ICU pattern, which differs between engines and versions.
 */
export function formatJalaliLong(date: Date): string {
  const parts = Object.fromEntries(
    jalaliLongFormat.formatToParts(date).map((part) => [part.type, part.value]),
  )
  return `${parts.weekday} ${parts.day} ${parts.month} ${parts.year}`
}

/** "۱۴۰۵/۰۸/۰۳" (Tehran calendar day). */
export function formatJalaliNumeric(date: Date): string {
  const parts = Object.fromEntries(
    jalaliNumericFormat.formatToParts(date).map((part) => [part.type, part.value]),
  )
  return `${parts.year}/${parts.month}/${parts.day}`
}
