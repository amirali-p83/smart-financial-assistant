import {
  MAX_AMOUNT_RIAL,
  formatJalaliLong,
  formatJalaliNumeric,
  formatToman,
  isAmountInRange,
  normalizeDigits,
  parseTomanToRial,
  rialFromApi,
  toPersianDigits,
} from './format'

describe('digits', () => {
  it('converts ASCII to Persian digits', () => {
    expect(toPersianDigits('1405/09/25')).toBe('۱۴۰۵/۰۹/۲۵')
  })
  it('normalizes Persian and Arabic-Indic digits', () => {
    expect(normalizeDigits('۱۲۳٤٥٦abc789')).toBe('123456abc789')
  })
})

describe('formatToman (R-02)', () => {
  it('formats whole tomans with separators', () => {
    expect(formatToman(200_000_000n)).toBe('۲۰,۰۰۰,۰۰۰')
    expect(formatToman(0n)).toBe('۰')
    expect(formatToman(10n)).toBe('۱')
  })
  it('shows one decimal digit when rials are not a multiple of 10', () => {
    expect(formatToman(123n)).toBe('۱۲٫۳')
    expect(formatToman(5n)).toBe('۰٫۵')
  })
  it('handles negatives', () => {
    expect(formatToman(-30_000_000n)).toBe('−۳,۰۰۰,۰۰۰')
  })
  it('is exact at the maximum amount (no float rounding)', () => {
    expect(formatToman(MAX_AMOUNT_RIAL)).toBe('۱,۰۰۰,۰۰۰,۰۰۰,۰۰۰')
    expect(formatToman(MAX_AMOUNT_RIAL + 1n)).toBe('۱,۰۰۰,۰۰۰,۰۰۰,۰۰۰٫۱')
  })
})

describe('parseTomanToRial (R-01/R-02)', () => {
  it('parses 20 million toman to 200,000,000 rial', () => {
    expect(parseTomanToRial('۲۰,۰۰۰,۰۰۰')).toBe(200_000_000n)
    expect(parseTomanToRial('20000000')).toBe(200_000_000n)
    expect(parseTomanToRial(' ۲۰ ۰۰۰ ۰۰۰ ')).toBe(200_000_000n)
    expect(parseTomanToRial('۲۰٬۰۰۰٬۰۰۰')).toBe(200_000_000n)
  })
  it.each(['', ' ', '1.5', '۱٫۵', '-5', '+5', '12a', '1e3', '0x10', '۱۲۳۴۵۶۷۸۹۰۱۲۳۴۵۶۷۸'])(
    'rejects %j',
    (text) => {
      expect(parseTomanToRial(text)).toBeNull()
    },
  )
  it('round-trips with formatToman', () => {
    for (const toman of [1n, 999n, 1_000n, 123_456_789n, 10n ** 12n]) {
      expect(parseTomanToRial(formatToman(toman * 10n))).toBe(toman * 10n)
    }
  })
})

describe('amount range', () => {
  it('matches the database limits', () => {
    expect(isAmountInRange(0n)).toBe(false)
    expect(isAmountInRange(1n)).toBe(true)
    expect(isAmountInRange(MAX_AMOUNT_RIAL)).toBe(true)
    expect(isAmountInRange(MAX_AMOUNT_RIAL + 1n)).toBe(false)
  })
})

describe('Jalali dates (R-03) — same values verified with jdatetime in the backend', () => {
  it('25 Azar 1405 is 2026-12-16', () => {
    const date = new Date('2026-12-16T12:00:00Z')
    expect(formatJalaliNumeric(date)).toBe('۱۴۰۵/۰۹/۲۵')
    expect(formatJalaliLong(date)).toBe('چهارشنبه ۲۵ آذر ۱۴۰۵')
  })
  it('3 Aban 1405 is 2026-10-25', () => {
    expect(formatJalaliNumeric(new Date('2026-10-25T12:00:00Z'))).toBe('۱۴۰۵/۰۸/۰۳')
  })
  it('30 Esfand 1403 exists (leap year) and is 2025-03-20', () => {
    expect(formatJalaliNumeric(new Date('2025-03-20T12:00:00Z'))).toBe('۱۴۰۳/۱۲/۳۰')
  })
  it('1 Farvardin 1405 is 2026-03-21', () => {
    expect(formatJalaliNumeric(new Date('2026-03-21T12:00:00Z'))).toBe('۱۴۰۵/۰۱/۰۱')
  })
  it('uses the Tehran calendar day, not UTC', () => {
    // 21:00 UTC on 2026-12-15 is already 00:30 on 2026-12-16 in Tehran (UTC+3:30).
    expect(formatJalaliNumeric(new Date('2026-12-15T21:00:00Z'))).toBe('۱۴۰۵/۰۹/۲۵')
  })
})

describe('rialFromApi (R-01)', () => {
  it('converts the integers the API sends', () => {
    expect(rialFromApi(200_000_000)).toBe(200_000_000n)
    expect(rialFromApi(-30_000_000)).toBe(-30_000_000n)
    expect(rialFromApi(Number(MAX_AMOUNT_RIAL))).toBe(MAX_AMOUNT_RIAL)
  })
  it.each([1.5, Number.NaN, Infinity, 2 ** 53, 1e21])('refuses %s', (value) => {
    expect(() => rialFromApi(value)).toThrow(RangeError)
  })
})
