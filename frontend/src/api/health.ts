import { useQuery } from '@tanstack/react-query'
import { apiRequest } from './client'
import type { components } from './schema'

/** Generated from the backend OpenAPI document (`pnpm gen:api`). */
export type ReadyStatus = components['schemas']['ReadyStatus']

export function useReadiness() {
  return useQuery({
    queryKey: ['health', 'ready'],
    queryFn: async () => (await apiRequest<ReadyStatus>('/health/ready')).data,
    retry: false,
    refetchInterval: 30_000,
  })
}
