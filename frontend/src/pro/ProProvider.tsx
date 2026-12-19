/**
 * Symbolic Pro subscription (v0.7.3 — placeholder, no real payment backend).
 *
 * The assistant (دستیار هوشمند) is locked behind a "Pro plan" that the user
 * "buys" through a symbolic payment-gateway page. Nothing is charged and no
 * API is involved: the flag lives in localStorage and a small context exposes
 * it. When a real billing backend lands, `fetchProStatus`/`activatePro` are
 * the only two functions to replace.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

const STORAGE_KEY = 'sfa.pro.active'
/** Route the "خرید اشتراک پرو" buttons navigate to (symbolic gateway page). */
export const PRO_CHECKOUT_ROUTE = '/pro/checkout'

export interface ProState {
  /** True when the (symbolic) Pro plan is active → the assistant unlocks. */
  isPro: boolean
  /** Symbolic activation, called by the gateway's success step. */
  activatePro: () => void
  /** Symbolic deactivation (useful for testing / "لغو اشتراک" later). */
  deactivatePro: () => void
}

export const ProContext = createContext<ProState | null>(null)

function readStored(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === '1'
  } catch {
    return false
  }
}

export function ProProvider({ children }: { children: ReactNode }) {
  const [isPro, setIsPro] = useState<boolean>(readStored)

  // Keep multiple tabs in sync (storage events) so the lock state never
  // diverges between them.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key === STORAGE_KEY) setIsPro(e.newValue === '1')
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const activatePro = useCallback(() => {
    try {
      localStorage.setItem(STORAGE_KEY, '1')
    } catch {
      /* private mode: the in-memory flag still works for this session */
    }
    setIsPro(true)
  }, [])

  const deactivatePro = useCallback(() => {
    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
    setIsPro(false)
  }, [])

  const value = useMemo<ProState>(
    () => ({ isPro, activatePro, deactivatePro }),
    [isPro, activatePro, deactivatePro],
  )

  return <ProContext.Provider value={value}>{children}</ProContext.Provider>
}

export function usePro(): ProState {
  const ctx = useContext(ProContext)
  if (!ctx) throw new Error('usePro must be used inside <ProProvider>')
  return ctx
}
