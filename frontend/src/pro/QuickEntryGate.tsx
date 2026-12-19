/**
 * v0.7.3: the assistant route gate (symbolic Pro paywall).
 *
 * Kept next to the Pro provider so both App.tsx and tests import the same
 * gate: without the (placeholder) subscription /quick-entry renders the lock
 * screen that funnels to /pro/checkout; Pro users get the real assistant.
 */

import { AssistantLockedPage } from '@/pages/AssistantLockedPage'
import { QuickEntryPage } from '@/pages/QuickEntryPage'
import { usePro } from '@/pro/ProProvider'

export function QuickEntryGate() {
  const { isPro } = usePro()
  return isPro ? <QuickEntryPage /> : <AssistantLockedPage />
}
