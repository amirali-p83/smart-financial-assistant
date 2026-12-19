/**
 * rialToApi: value → JSON number. Rejects null/out-of-range so a bad amount
 * can never silently serialize (mirrors the DB CHECK 1..10^13).
 */

import { isAmountInRange } from '@/lib/format'

export function rialToApi(value: bigint | null): number {
  if (value === null) throw new TypeError('مبلغ اجباری است.')
  if (!isAmountInRange(value)) throw new RangeError('مبلغ خارج از بازه‌ی مجاز است.')
  const asNumber = Number(value)
  if (!Number.isSafeInteger(asNumber) || BigInt(asNumber) !== value) {
    throw new RangeError('مبلغ خارج از بازه‌ی عددی امن است.')
  }
  return asNumber
}
