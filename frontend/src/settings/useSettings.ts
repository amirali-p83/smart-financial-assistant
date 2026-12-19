/**
 * User settings (display unit + reminder offsets) loaded via TanStack Query
 * from GET /me/settings and patched through PATCH /me/settings.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiRequest } from '@/api/client'
import type { components } from '@/api/schema'

/** display_unit is an inline enum on SettingsView (no named schema). */
export type DisplayUnit = 'toman' | 'rial'
export type SettingsView = components['schemas']['SettingsView']

const SETTINGS_KEY = ['me', 'settings'] as const

export function useSettings() {
  return useQuery({
    queryKey: SETTINGS_KEY,
    queryFn: async () => (await apiRequest<SettingsView>('/me/settings')).data,
    staleTime: 5 * 60_000,
  })
}

export function useUpdateSettings() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (patch: { display_unit?: DisplayUnit; reminder_offsets?: number[] }) =>
      (
        await apiRequest<SettingsView>('/me/settings', {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(patch),
        })
      ).data,
    onSuccess: (data) => {
      queryClient.setQueryData(SETTINGS_KEY, data)
      // unit affects every rendered amount; refresh everything money-related.
      queryClient.invalidateQueries()
    },
  })
}
