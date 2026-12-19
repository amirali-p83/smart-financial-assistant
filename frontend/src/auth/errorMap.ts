/**
 * Maps API error codes/details onto RHF field errors. Field errors land under
 * the matching input; anything else becomes a single form-level error.
 */

import { ApiError } from '@/api/client'

export interface MappedErrors {
  fields: Record<string, { message: string }>
  formError: string | null
}

/** `fallbackField` receives form-level codes (e.g. WEAK_PASSWORD) as a field error. */
export function mapApiErrorToFields(error: unknown, fallbackField?: string): MappedErrors {
  if (!(error instanceof ApiError)) {
    return { fields: {}, formError: 'خطای غیرمنتظره رخ داد.' }
  }
  const fields: Record<string, { message: string }> = {}
  for (const detail of error.details) {
    if (typeof detail.field === 'string' && detail.field) {
      fields[detail.field] = { message: detail.issue ? issueText(detail.issue) : error.message }
    }
  }
  let formError: string | null = null
  if (Object.keys(fields).length === 0) {
    // No field-scoped details: either a form-level code or the generic message.
    formError = error.message
    if (fallbackField && isFormLevelCode(error.code)) {
      fields[fallbackField] = { message: error.message }
      formError = null
    }
  }
  return { fields, formError }
}

function isFormLevelCode(code: string): boolean {
  return ['WEAK_PASSWORD', 'INVALID_CREDENTIALS', 'EMAIL_NOT_FOUND'].includes(code)
}

function issueText(issue: string): string {
  const texts: Record<string, string> = {
    missing: 'این فیلد الزامی است.',
    empty: 'این فیلد الزامی است.',
    value_error: 'مقدار واردشده معتبر نیست.',
    too_long: 'مقدار بیش از حد طولانی است.',
    not_a_uuid: 'مقدار معتبر نیست.',
  }
  return texts[issue] ?? 'مقدار واردشده معتبر نیست.'
}
