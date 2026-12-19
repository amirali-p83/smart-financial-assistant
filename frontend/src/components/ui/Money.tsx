/**
 * Money display in the user's chosen unit (toman/rial), bdi+dir=ltr so the
 * digits never flip inside RTL sentences. Amount arrives as integer rials
 * (number from the API) and is handled with BigInt only.
 */

import { formatToman, rialFromApi, toPersianDigits } from '@/lib/format'
import { useSettings } from '@/settings/useSettings'

export interface MoneyProps {
  /** Integer rials from the API. */
  rial: number
  /** Show the unit label (تومان/ریال). Default true. */
  showUnit?: boolean
  /** Font weight/tone tweaks. */
  className?: string
}

function formatRial(rial: bigint): string {
  return toPersianDigits(rial.toLocaleString('en-US'))
}

export function Money({ rial, showUnit = true, className }: MoneyProps) {
  const { data: settings } = useSettings()
  const unit = settings?.display_unit ?? 'toman'
  const value = rialFromApi(rial)
  const text = unit === 'toman' ? formatToman(value) : formatRial(value)
  const unitLabel = unit === 'toman' ? 'تومان' : 'ریال'
  return (
    <span className={className}>
      <bdi dir="ltr" className="tabular-nums">
        {text}
      </bdi>
      {showUnit ? ` ${unitLabel}` : null}
    </span>
  )
}
