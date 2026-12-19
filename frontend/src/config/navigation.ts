import {
  ArrowLeftRight,
  Bell,
  ChartColumn,
  FileBadge,
  HandCoins,
  House,
  Mic,
  Settings,
  Wallet,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  /** Present only for items shown in the mobile bottom bar (label may be shorter). */
  bottom?: { label: string; order: number }
  /** v0.7.3: symbolic Pro lock — shows a lock badge until the (placeholder)
   *  subscription is active. Only the assistant is Pro-gated for now. */
  proLocked?: boolean
}

/** Order follows the sidebar of the uploaded desktop.html mockup (without a
 * dedicated parties page — party names are entered inline when registering a
 * cheque or debt, see useResolveParty). */
export const NAV_ITEMS: readonly NavItem[] = [
  { to: '/', label: 'داشبورد', icon: House, bottom: { label: 'خانه', order: 1 } },
  { to: '/quick-entry', label: 'دستیار هوشمند', icon: Mic, proLocked: true },
  {
    to: '/transactions',
    label: 'تراکنش‌ها',
    icon: ArrowLeftRight,
    bottom: { label: 'تراکنش‌ها', order: 2 },
  },
  { to: '/accounts', label: 'حساب‌ها', icon: Wallet },
  { to: '/cheques', label: 'چک‌ها', icon: FileBadge, bottom: { label: 'چک‌ها', order: 3 } },
  { to: '/debts', label: 'بدهی‌ها و مطالبات', icon: HandCoins },
  { to: '/reports', label: 'گزارش‌ها', icon: ChartColumn, bottom: { label: 'گزارش‌ها', order: 4 } },
  { to: '/reminders', label: 'یادآوری‌ها', icon: Bell },
  { to: '/settings', label: 'تنظیمات', icon: Settings },
]

export const BOTTOM_NAV_ITEMS = NAV_ITEMS.filter(
  (item): item is NavItem & { bottom: NonNullable<NavItem['bottom']> } => item.bottom !== undefined,
).sort((a, b) => a.bottom.order - b.bottom.order)
