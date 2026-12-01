import React from 'react'
import { AlertCircle, KeyRound, RefreshCw, ShieldAlert } from 'lucide-react'
import { Button } from './button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from './card'

interface EmptyStateProps {
  icon?: React.ReactNode
  title: string
  description: string
  action?: React.ReactNode
}

export function EmptyState({ icon, title, description, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed bg-muted/20 px-6 py-12 text-center">
      {icon && <div className="mb-3 text-muted-foreground/80">{icon}</div>}
      <h3 className="text-sm font-semibold">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-muted-foreground leading-relaxed">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

interface ErrorStateProps {
  title?: string
  message: string
  onRetry?: () => void
  status?: number
}

export function ErrorState({
  title = 'Unable to load data',
  message,
  onRetry,
  status,
}: ErrorStateProps) {
  const isForbidden = status === 403
  return (
    <Card className="border-red-200 bg-red-50/60 dark:border-red-900 dark:bg-red-950/30">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-sm text-red-700 dark:text-red-300">
          {isForbidden ? <ShieldAlert className="h-4 w-4" /> : <AlertCircle className="h-4 w-4" />}
          {isForbidden ? 'Permission Required' : title}
        </CardTitle>
        <CardDescription className="text-xs text-red-700/90 dark:text-red-300/90">
          {message}
        </CardDescription>
      </CardHeader>
      {onRetry && (
        <CardContent>
          <Button variant="outline" size="sm" onClick={onRetry}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Retry
          </Button>
        </CardContent>
      )}
    </Card>
  )
}

export function AuthRequiredBanner({ onOpenAuth }: { onOpenAuth: () => void }) {
  return (
    <Card className="border-amber-300 bg-amber-50/70 dark:border-amber-800 dark:bg-amber-950/30">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-base">
          <KeyRound className="h-4 w-4 text-amber-600" /> Sign In Required
        </CardTitle>
        <CardDescription>
          Connect an active CarbonLedger AI Bearer session token to access organization emissions data, upload evidence, and manage approvals.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Button size="sm" onClick={onOpenAuth}>
          <KeyRound className="mr-1.5 h-3.5 w-3.5" /> Connect Session Token
        </Button>
      </CardContent>
    </Card>
  )
}
