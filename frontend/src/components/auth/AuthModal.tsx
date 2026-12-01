import React, { useEffect, useState } from 'react'
import { KeyRound, ShieldCheck } from 'lucide-react'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { useToast } from '@/contexts/ToastContext'
import { decodeJwtIdentity } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'

export function AuthModal() {
  const {
    authModalOpen,
    closeAuthModal,
    token,
    loginWithToken,
    logout,
    isAuthenticated,
    sessionExpiredMessage,
    identity,
    activeRole,
  } = useWorkspace()
  const toast = useToast()
  const [inputToken, setInputToken] = useState<string>(token || '')

  useEffect(() => {
    setInputToken(token || '')
  }, [token, authModalOpen])

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const cleaned = inputToken.trim()
    if (!cleaned) {
      toast.error('Token required', 'Paste a valid Supabase or API Bearer JWT.')
      return
    }
    const parsed = decodeJwtIdentity(cleaned)
    if (parsed?.isExpired) {
      toast.error('Token expired', 'The provided JWT appears to be expired already.')
      return
    }
    loginWithToken(cleaned)
    toast.success('Session connected', parsed?.email ? `Signed in as ${parsed.email}` : 'Token saved.')
  }

  return (
    <Dialog
      open={authModalOpen}
      onClose={closeAuthModal}
      title="CarbonLedger AI Authentication"
      description="Authenticate using your server-verified Supabase / API Bearer JWT. Roles are enforced strictly by the backend."
    >
      {sessionExpiredMessage && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
          {sessionExpiredMessage}
        </div>
      )}

      {isAuthenticated && identity && (
        <div className="rounded-lg border bg-muted/40 p-3 text-xs space-y-1">
          <div className="flex items-center gap-1.5 font-semibold text-foreground">
            <ShieldCheck className="h-4 w-4 text-primary" /> Active Session
          </div>
          {identity.email && <div>Email: {identity.email}</div>}
          {identity.sub && <div className="font-mono">User ID: {identity.sub}</div>}
          <div>
            Verified Organization Role:{' '}
            <span className="font-semibold uppercase">{activeRole || 'resolving…'}</span>
          </div>
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-3">
        <div>
          <label htmlFor="cl-jwt-input" className="mb-1.5 block text-xs font-medium text-muted-foreground">
            Bearer JWT Token
          </label>
          <textarea
            id="cl-jwt-input"
            rows={3}
            value={inputToken}
            onChange={(e) => setInputToken(e.target.value)}
            placeholder="eyJhbGciOi..."
            className="w-full rounded-md border bg-background px-3 py-2 font-mono text-xs focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>
        <div className="flex items-center justify-between gap-2 pt-1">
          {token ? (
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => {
                logout()
                closeAuthModal()
                toast.info('Signed out', 'Session token cleared from this browser.')
              }}
            >
              Sign Out
            </Button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <Button type="button" variant="outline" size="sm" onClick={closeAuthModal}>
              Cancel
            </Button>
            <Button type="submit" size="sm">
              <KeyRound className="mr-1.5 h-3.5 w-3.5" /> Save Session
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  )
}
