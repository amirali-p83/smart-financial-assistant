/**
 * Persian labels for API enums, used across list pages and the dashboard.
 * Centralized so a label never drifts between pages.
 */

import type {
  AccountType,
  ChequeDirection,
  ChequeStatus,
  DebtDirection,
  DebtOrigin,
  DebtStatus,
  PartyType,
  TransactionKind,
  TransactionStatus,
} from '@/api/resources'
import type { ReminderSource, ReminderStatus } from '@/api/reminders'

export const TRANSACTION_KIND_LABELS: Record<TransactionKind, string> = {
  income: 'درآمد',
  expense: 'هزینه',
  transfer: 'انتقال',
  debt_principal: 'اصل بدهی',
  debt_settlement: 'تسویه بدهی',
  cheque_clearing: 'وصول چک',
  reversal: 'معکوس',
}

export const TRANSACTION_STATUS_LABELS: Record<TransactionStatus, string> = {
  posted: 'ثبت‌شده',
  voided: 'باطل‌شده',
}

export const ACCOUNT_TYPE_LABELS: Record<AccountType, string> = {
  cash: 'نقد',
  bank: 'بانک',
  pos: 'کار‌تخفیف (POS)',
  other: 'سایر',
}

export const CHEQUE_DIRECTION_LABELS: Record<ChequeDirection, string> = {
  received: 'دریافتی',
  issued: 'صادره',
}

export const CHEQUE_STATUS_LABELS: Record<ChequeStatus, string> = {
  pending: 'در جریان',
  cleared: 'وصول‌شده',
  bounced: 'برگشتی',
  cancelled: 'باطل‌شده',
}

export const CHEQUE_STATUS_TONE: Record<
  ChequeStatus,
  'green' | 'red' | 'purple' | 'orange' | 'neutral'
> = {
  pending: 'orange',
  cleared: 'green',
  bounced: 'red',
  cancelled: 'neutral',
}

export const DEBT_DIRECTION_LABELS: Record<DebtDirection, string> = {
  payable: 'بدهی',
  receivable: 'مطالبات',
}

export const DEBT_STATUS_LABELS: Record<DebtStatus, string> = {
  open: 'باز',
  partial: 'نسخه‌ای',
  settled: 'تسویه‌شده',
  cancelled: 'باطل‌شده',
}

export const DEBT_ORIGIN_LABELS: Record<DebtOrigin, string> = {
  loan: 'وام',
  credit_purchase: 'خرید اعتباری',
  credit_sale: 'فروش اعتباری',
  other: 'سایر',
}

export const PARTY_TYPE_LABELS: Record<PartyType, string> = {
  person: 'شخص حقیقی',
  company: 'شخص حقوقی',
}

export const REMINDER_SOURCE_LABELS: Record<ReminderSource, string> = {
  cheque: 'چک',
  debt: 'بدهی/طلب',
}

export const REMINDER_STATUS_LABELS: Record<ReminderStatus, string> = {
  pending: 'در انتظار ارسال',
  sent: 'ارسال‌شده',
  failed: 'ناموفق',
  cancelled: 'رد‌شده',
}

export const REMINDER_STATUS_TONE: Record<
  ReminderStatus,
  'green' | 'red' | 'purple' | 'orange' | 'neutral'
> = {
  pending: 'orange',
  sent: 'green',
  failed: 'red',
  cancelled: 'neutral',
}

/** "۱۴۰۵/۰۹" from a jalali year + 1-based month. */
export function jalaliYearMonthLabel(year: number, month: number): string {
  const fa = (n: number) => n.toLocaleString('fa-IR-u-nu-arabext', { useGrouping: false })
  return `${fa(year)}/${fa(month).padStart(2, '۰')}`
}
