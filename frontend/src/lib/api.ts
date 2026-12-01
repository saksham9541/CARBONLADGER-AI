/**
 * Centralized typed API client for CarbonLedger AI.
 *
 * Design rules:
 * - Backend base URL is configured via VITE_API_BASE_URL (defaulting to Vite proxy or localhost:8000).
 * - Never hardcode secrets or Nexus API keys.
 * - Client NEVER trusts JWT role claims for authorization; authoritative roles come from backend membership APIs.
 * - Frontend NEVER performs carbon arithmetic.
 */

import { API_BASE_URL } from './constants'

export interface ApiResponse<T> {
  data?: T
  error?: string
  status: number
  validationErrors?: Array<{ loc?: string[]; msg?: string }>
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
}

export class ApiClientError extends Error {
  status: number
  code?: string
  details?: unknown

  constructor(message: string, status: number, code?: string, details?: unknown) {
    super(message)
    this.name = 'ApiClientError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export interface JwtIdentity {
  sub?: string
  email?: string
  exp?: number
  isExpired: boolean
}

const TOKEN_STORAGE_KEY = 'carbonledger_auth_token'
const UNAUTHORIZED_EVENT = 'carbonledger:auth:unauthorized'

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
    // Ignore storage restrictions
  }
}

export function decodeJwtIdentity(token: string | null): JwtIdentity | null {
  if (!token || !token.includes('.')) return null
  try {
    const parts = token.split('.')
    if (parts.length < 2) return null
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
    const jsonStr = atob(padded)
    const payload = JSON.parse(jsonStr) as Record<string, unknown>
    const exp = typeof payload.exp === 'number' ? payload.exp : undefined
    const isExpired = exp !== undefined ? Date.now() / 1000 >= exp : false
    return {
      sub: typeof payload.sub === 'string' ? payload.sub : undefined,
      email: typeof payload.email === 'string' ? payload.email : undefined,
      exp,
      isExpired,
    }
  } catch {
    return null
  }
}

export function onUnauthorizedSession(listener: (detail: string) => void): () => void {
  if (typeof window === 'undefined') return () => {}
  const handler = (ev: Event) => {
    const custom = ev as CustomEvent<string>
    listener(custom.detail || 'Session expired or invalid token')
  }
  window.addEventListener(UNAUTHORIZED_EVENT, handler)
  return () => window.removeEventListener(UNAUTHORIZED_EVENT, handler)
}

function notifyUnauthorized(message: string) {
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT, { detail: message }))
  }
}

export function buildApiUrl(endpoint: string): string {
  const base = (API_BASE_URL || '').replace(/\/+$/, '')
  const path = endpoint.startsWith('/') ? endpoint : `/${endpoint}`
  if (!base) return path
  if (base.endsWith('/api') && path.startsWith('/api/')) {
    return `${base}${path.slice(4)}`
  }
  return `${base}${path}`
}

function buildAuthHeaders(customHeaders?: HeadersInit): Record<string, string> {
  const token = getAuthToken()
  const base: Record<string, string> = {}
  if (token) {
    base.Authorization = `Bearer ${token}`
  }
  if (customHeaders && typeof customHeaders === 'object' && !Array.isArray(customHeaders)) {
    return { ...base, ...(customHeaders as Record<string, string>) }
  }
  return base
}

function extractErrorMessage(errorData: Record<string, unknown>, status: number): string {
  if (typeof errorData.message === 'string' && errorData.message) {
    return errorData.message
  }
  if (typeof errorData.detail === 'string' && errorData.detail) {
    return errorData.detail
  }
  if (Array.isArray(errorData.detail)) {
    const msgs = errorData.detail
      .map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          const loc = Array.isArray((item as { loc?: unknown[] }).loc)
            ? (item as { loc: unknown[] }).loc.slice(1).join('.')
            : ''
          return loc ? `${loc}: ${String((item as { msg: unknown }).msg)}` : String((item as { msg: unknown }).msg)
        }
        return String(item)
      })
      .filter(Boolean)
    if (msgs.length > 0) return msgs.join('; ')
  }
  if (errorData.detail && typeof errorData.detail === 'object' && 'message' in errorData.detail) {
    return String((errorData.detail as { message: unknown }).message)
  }
  if (status === 401) return 'Authentication required or session expired. Please sign in.'
  if (status === 403) return 'Access denied: insufficient permissions for this organization or action.'
  if (status === 404) return 'Requested resource was not found.'
  return `Request failed with HTTP ${status}`
}

async function request<T>(
  endpoint: string,
  options?: RequestInit,
  includeJsonContentType = true,
): Promise<ApiResponse<T>> {
  try {
    const authHeaders = buildAuthHeaders(options?.headers)
    const headers: Record<string, string> = includeJsonContentType
      ? { 'Content-Type': 'application/json', ...authHeaders }
      : authHeaders

    const response = await fetch(buildApiUrl(endpoint), {
      ...options,
      headers,
    })

    if (!response.ok) {
      const errorData = (await response.json().catch(() => ({}))) as Record<string, unknown>
      const detail = extractErrorMessage(errorData, response.status)
      if (response.status === 401) {
        notifyUnauthorized(detail)
      }
      return {
        error: detail,
        status: response.status,
        validationErrors: Array.isArray(errorData.detail) ? errorData.detail : undefined,
      }
    }

    if (response.status === 204) {
      return { status: 204 }
    }

    const data: T = await response.json()
    return { data, status: response.status }
  } catch (err) {
    return {
      error: err instanceof Error ? err.message : 'Network error — unable to reach backend API.',
      status: 0,
    }
  }
}

export async function apiOrThrow<T>(promise: Promise<ApiResponse<T>>): Promise<T> {
  const res = await promise
  if (res.error !== undefined || res.status === 0 || res.status >= 400) {
    throw new ApiClientError(res.error || `HTTP ${res.status}`, res.status)
  }
  return res.data as T
}

export const api = {
  get: <T>(endpoint: string, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'GET', headers }),

  post: <T>(endpoint: string, body?: unknown, headers?: HeadersInit) =>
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

  upload: <T>(endpoint: string, formData: FormData, headers?: HeadersInit) =>
    request<T>(endpoint, { method: 'POST', body: formData, headers }, false),

  uploadWithProgress: <T>(
    endpoint: string,
    formData: FormData,
    onProgress?: (percent: number) => void,
  ): Promise<ApiResponse<T>> => {
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', buildApiUrl(endpoint), true)
      const headers = buildAuthHeaders()
      Object.entries(headers).forEach(([k, v]) => xhr.setRequestHeader(k, v))

      xhr.upload.onprogress = (ev) => {
        if (ev.lengthComputable && onProgress) {
          onProgress(Math.round((ev.loaded / ev.total) * 100))
        }
      }

      xhr.onload = () => {
        let parsed: Record<string, unknown> = {}
        try {
          parsed = JSON.parse(xhr.responseText || '{}') as Record<string, unknown>
        } catch {
          parsed = {}
        }
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve({ data: parsed as unknown as T, status: xhr.status })
        } else {
          const msg = extractErrorMessage(parsed, xhr.status)
          if (xhr.status === 401) notifyUnauthorized(msg)
          resolve({ error: msg, status: xhr.status })
        }
      }

      xhr.onerror = () => {
        resolve({ error: 'Network error during file upload.', status: 0 })
      }

      xhr.send(formData)
    })
  },

  fetchBinaryUrl: async (endpoint: string): Promise<{ url?: string; error?: string }> => {
    try {
      const response = await fetch(buildApiUrl(endpoint), {
        method: 'GET',
        headers: buildAuthHeaders(),
      })
      if (!response.ok) {
        if (response.status === 401) {
          notifyUnauthorized('Session expired while retrieving protected evidence file.')
        }
        return { error: `HTTP error ${response.status}` }
      }
      const blob = await response.blob()
      return { url: URL.createObjectURL(blob) }
    } catch (err) {
      return { error: err instanceof Error ? err.message : 'Failed to fetch protected file' }
    }
  },
}
