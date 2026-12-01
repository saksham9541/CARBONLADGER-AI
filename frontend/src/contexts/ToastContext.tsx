import React, { createContext, useCallback, useContext, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from 'lucide-react'

export type ToastVariant = 'success' | 'error' | 'warning' | 'info'

export interface ToastItem {
  id: string
  variant: ToastVariant
  title: string
  description?: string
}

interface ToastContextValue {
  toasts: ToastItem[]
  pushToast: (item: Omit<ToastItem, 'id'>) => void
  dismissToast: (id: string) => void
  success: (title: string, description?: string) => void
  error: (title: string, description?: string) => void
  warning: (title: string, description?: string) => void
  info: (title: string, description?: string) => void
}

const ToastContext = createContext<ToastContextValue | null>(null)

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }, [])

  const pushToast = useCallback(
    (item: Omit<ToastItem, 'id'>) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
      setToasts((prev) => [...prev.slice(-3), { ...item, id }])
      setTimeout(() => dismissToast(id), 5000)
    },
    [dismissToast],
  )

  const success = useCallback(
    (title: string, description?: string) => pushToast({ variant: 'success', title, description }),
    [pushToast],
  )
  const error = useCallback(
    (title: string, description?: string) => pushToast({ variant: 'error', title, description }),
    [pushToast],
  )
  const warning = useCallback(
    (title: string, description?: string) => pushToast({ variant: 'warning', title, description }),
    [pushToast],
  )
  const info = useCallback(
    (title: string, description?: string) => pushToast({ variant: 'info', title, description }),
    [pushToast],
  )

  return (
    <ToastContext.Provider value={{ toasts, pushToast, dismissToast, success, error, warning, info }}>
      {children}
      {/* Accessible live region for notifications */}
      <div
        aria-live="polite"
        aria-atomic="true"
        className="fixed bottom-4 right-4 z-[100] flex w-full max-w-sm flex-col gap-2 px-4 sm:px-0 pointer-events-none"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`pointer-events-auto flex items-start gap-3 rounded-lg border p-3.5 shadow-lg bg-card text-card-foreground transition-all ${
              t.variant === 'error'
                ? 'border-red-300 dark:border-red-800'
                : t.variant === 'warning'
                  ? 'border-amber-300 dark:border-amber-800'
                  : t.variant === 'success'
                    ? 'border-emerald-300 dark:border-emerald-800'
                    : 'border-border'
            }`}
          >
            {t.variant === 'success' && <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />}
            {t.variant === 'error' && <XCircle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />}
            {t.variant === 'warning' && <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />}
            {t.variant === 'info' && <Info className="h-4 w-4 text-blue-600 shrink-0 mt-0.5" />}
            <div className="flex-1 min-w-0">
              <p className="text-sm font-semibold leading-tight">{t.title}</p>
              {t.description && <p className="text-xs text-muted-foreground mt-1 break-words">{t.description}</p>}
            </div>
            <button
              type="button"
              onClick={() => dismissToast(t.id)}
              aria-label="Dismiss notification"
              className="rounded p-1 text-muted-foreground hover:bg-muted"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast() {
  const ctx = useContext(ToastContext)
  if (!ctx) throw new Error('useToast must be used inside ToastProvider')
  return ctx
}
