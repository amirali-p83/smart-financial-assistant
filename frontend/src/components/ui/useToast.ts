/**
 * Toast context + hook, isolated from the <ToastProvider> component so fast
 * refresh can treat the component file as a pure component boundary.
 */

import { createContext, useContext } from 'react'

export interface Toast {
  id: number
  message: string
  variant?: 'success' | 'error' | 'info'
}

export const ToastContext = createContext<(message: string, variant?: Toast['variant']) => void>(
  () => {
    /* replaced by provider */
  },
)

export function useToast() {
  return useContext(ToastContext)
}
