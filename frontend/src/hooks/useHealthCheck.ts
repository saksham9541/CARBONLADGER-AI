import { useQuery } from '@tanstack/react-query'
import { api, apiOrThrow } from '@/lib/api'

export interface HealthStatus {
  status: 'ok' | 'degraded' | 'error'
  version: string
  timestamp: string
  environment: string
  services: Record<string, 'ok' | 'degraded' | 'error' | 'unconfigured'>
}

export function useHealthCheck() {
  const query = useQuery({
    queryKey: ['health'],
    queryFn: () => apiOrThrow(api.get<HealthStatus>('/api/health')),
    staleTime: 30_000,
    retry: false,
  })

  return {
    health: query.data ?? null,
    loading: query.isLoading,
    error: query.error instanceof Error ? query.error.message : null,
  }
}
