import { QueryClient } from '@tanstack/react-query'
import { ApiClientError } from './api'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 20_000,
      refetchOnWindowFocus: false,
      retry: (failureCount, error) => {
        if (error instanceof ApiClientError) {
          if ([400, 401, 403, 404, 409, 422].includes(error.status)) {
            return false
          }
        }
        return failureCount < 1
      },
    },
    mutations: {
      retry: false,
    },
  },
})
