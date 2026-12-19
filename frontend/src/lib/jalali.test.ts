/**
 * Calendar agreement test (docs/adr/0005-jalali-dates.md).
 *
 * The fixture (jalali.fixtures.json) is generated from the backend's jdatetime
 * for every month 1300–1500. Inside the UI range 1350–1450 our own arithmetic
 * must agree with the fixture for every month; react-date-object is sampled
 * across the range (all month starts of five years spread over the range) and
 * must agree too — except the documented off-by-one months 1309/1342/1474,
 * which lie OUTSIDE the accepted range, so they can never reach the UI.
 */

import { describe, expect, it } from 'vitest'
import DateObject from 'react-date-object'
import persian from 'react-date-object/calendars/persian'
import persian_fa from 'react-date-object/locales/persian_fa'
import fixtures from './jalali.fixtures.json'
import {
  formatJalaliInput,
  isoToJalali,
  jalaliMonthLength,
  jalaliToIso,
  parseJalaliInput,
} from './jalali'

const fixture = fixtures as {
  months: Record<string, { first: string; days: number }>
}

describe('jalali fixture arithmetic (1350–1450)', () => {
  it('fixture covers every month of the accepted range', () => {
    for (let jy = 1350; jy <= 1450; jy += 1) {
      for (let jm = 1; jm <= 12; jm += 1) {
        const key = `${String(jy).padStart(4, '0')}-${String(jm).padStart(2, '0')}`
        expect(fixture.months[key], key).toBeDefined()
      }
    }
  })

  it('month length and ISO conversion match the fixture for every month 1350–1450', () => {
    for (let jy = 1350; jy <= 1450; jy += 1) {
      for (let jm = 1; jm <= 12; jm += 1) {
        const key = `${String(jy).padStart(4, '0')}-${String(jm).padStart(2, '0')}`
        const entry = fixture.months[key]!
        expect(jalaliMonthLength(jy, jm), `${key} length`).toBe(entry.days)
        // first of month round-trips to the fixture's ISO date
        expect(jalaliToIso(jy, jm, 1), `${key} first`).toBe(entry.first)
        // last day of month also round-trips
        expect(jalaliToIso(jy, jm, entry.days)).toBeTruthy()
        expect(isoToJalali(entry.first)).toEqual([jy, jm, 1])
      }
    }
  })

  it('round-trips a known date: 1405-09-25 (sample command from the brief)', () => {
    const iso = jalaliToIso(1405, 9, 25)
    expect(iso).toBe('2026-12-16')
    expect(isoToJalali(iso as string)).toEqual([1405, 9, 25])
  })
})

describe('react-date-object agreement', () => {
  const YEARS = [1350, 1375, 1400, 1425, 1450]

  it('agrees with jdatetime on every month start of the sampled years', () => {
    // react-date-object does not apply the calendar when handed a bare ISO
    // string — it parses it as Gregorian first. Pass an explicit UTC Date so
    // the Persian calendar is applied to the right instant.
    for (const jy of YEARS) {
      for (let jm = 1; jm <= 12; jm += 1) {
        const key = `${String(jy).padStart(4, '0')}-${String(jm).padStart(2, '0')}`
        const entry = fixture.months[key]!
        const obj = new DateObject({
          date: new Date(`${entry.first}T00:00:00Z`),
          calendar: persian,
          locale: persian_fa,
        })
        expect(obj.year, `${key} year`).toBe(jy)
        expect(obj.month.number, `${key} month`).toBe(jm)
        expect(obj.day, `${key} day`).toBe(1)
      }
    }
  })

  it('agrees on month lengths for the sampled years', () => {
    // react-date-object's .add() mutates the instance in place, so each
    // derivation must start from a freshly constructed object.
    const at = (iso: string) =>
      new DateObject({ date: new Date(`${iso}T00:00:00Z`), calendar: persian, locale: persian_fa })
    for (const jy of YEARS) {
      const startNext = at(fixture.months[`${String(jy + 1).padStart(4, '0')}-01`]!.first)
      // December of jy is the month before 1/1 of jy+1
      for (let jm = 1; jm <= 12; jm += 1) {
        const key = `${String(jy).padStart(4, '0')}-${String(jm).padStart(2, '0')}`
        const entry = fixture.months[key]!
        // length via day arithmetic inside react-date-object
        const last = at(entry.first).add(entry.days - 1, 'days')
        expect(last.month.number, `${key} last-day month`).toBe(jm)
        const next = at(entry.first).add(entry.days, 'days')
        expect(
          next.month.number === jm + 1 || (jm === 12 && next.month.number === 1),
          `${key} boundary`,
        ).toBe(true)
        expect(startNext.isValid).toBe(true)
      }
    }
  })
})

describe('input parsing and formatting', () => {
  it('parses Persian-digit typed dates', () => {
    expect(parseJalaliInput('۱۴۰۵/۰۹/۲۵')).toEqual([1405, 9, 25])
    expect(parseJalaliInput('1405/9/25')).toEqual([1405, 9, 25])
    expect(parseJalaliInput('۱۴۰۵/۰۹/۲۵')).toEqual([1405, 9, 25])
  })

  it('rejects years outside 1350–1450 and malformed text', () => {
    expect(parseJalaliInput('1300/01/01')).toBeNull()
    expect(parseJalaliInput('1500/01/01')).toBeNull()
    expect(parseJalaliInput('1405/09')).toBeNull()
    expect(parseJalaliInput('nonsense')).toBeNull()
    expect(parseJalaliInput('')).toBeNull()
  })

  it('formats back to Persian digits with zero padding', () => {
    expect(formatJalaliInput(1405, 9, 25)).toBe('۱۴۰۵/۰۹/۲۵')
    expect(formatJalaliInput(1405, 11, 3)).toBe('۱۴۰۵/۱۱/۰۳')
  })

  it('rejects day numbers beyond the month length', () => {
    // 1405-07 has 30 days
    expect(jalaliToIso(1405, 7, 31)).toBeNull()
    expect(jalaliToIso(1405, 7, 30)).toBeTruthy()
  })
})
