/**
 * Typed API client for CarbonLedger AI.
 *
 * This module handles all HTTP communication with the FastAPI backend.
 * The frontend NEVER performs carbon arithmetic — all calculations,
 * unit conversions, and factor lookups happen server-side.
 */

import { API_BASE_URL } from './constants'

export interface ApiResponse<T> {
  data?: T
  error?: string
  status: number
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
}

const TOKEN_STORAGE_KEY = 'carbonledger_auth_token'

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token && token.trim()) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token.trim())
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY)
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
}

function buildAuthHeaders(customHeaders?: HeadersInit): HeadersInit {
  const token = getAuthToken()
  const base: Record<string, string> = {}
  if (token) {
    base.Authorization = `Bearer ${token}`
  }
  return {
    ...base,
    ...(customHeaders as Record<string, string> | undefined),
  }
}

async function request<T>(
  endpoint: string,
  options?: RequestInit,
  includeJsonContentType = true,
): Promise<ApiResponse<T>> {
  try {
    const authHeaders = buildAuthHeaders(options?.headers)
    const headers: Record<string, string> = includeJsonContentType
      ? { 'Content-Type': 'application/json', ...(authHeaders as Record<string, string>) }
      : { ...(authHeaders as Record<string, string>) }

    const response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...options,
      headers,
    })

    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}))
      const detail =
        typeof errorData.detail === 'string'
          ? errorData.detail
          : errorData.detail?.message || `HTTP error ${response.status}`
      return {
        error: detail,
        status: response.status,
      }
    }

    if (response.status === 204) {
      return { status: 204 }
    }

    const data: T = await response.json()
    return { data, status: response.status }
  } catch (err) {
    return {
      error: err instanceof Error ? err.message : 'Network error — is the backend running?',
      status: 0,
    }
  }
}

export const api = {
  get: <T>(endpoint: string, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'GET', headers }),

  post: <T>(endpoint: string, body: unknown, headers?: HeadersInit) =>
    request<T>(endpoint, {
      method: 'POST',
      body: body !== undefined ? JSON.stringify(body) : undefined,
      headers,
    }),

  put: <T>(endpoint: string, body: unknown, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'PUT', body: JSON.stringify(body), headers }),

  patch: <T>(endpoint: string, body: unknown, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'PATCH', body: JSON.stringify(body), headers }),

  delete: <T>(endpoint: string, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'DELETE', headers }),

  /** Upload files using multipart/form-data */
  upload: <T>(endpoint: string, formData: FormData, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'POST', body: formData, headers }, false),

  /** Fetch authenticated binary endpoint (preview or download) as a Blob URL */
  fetchBinaryUrl: async (endpoint: string): Promise<{ url?: string; error?: string }> => {
    try {
      const response = await fetch(`${API_BASE_URL}${endpoint}`, {
        method: 'GET',
        headers: buildAuthHeaders(),
      })
      if (!response.ok) {
        return { error: `HTTP error ${response.status}` }
      }
      const blob = await response.blob()
      return { url: URL.createObjectURL(blob) }
    } catch (err) {
      return { error: err instanceof Error ? err.message : 'Failed to fetch evidence file' }
    }
  },
}
