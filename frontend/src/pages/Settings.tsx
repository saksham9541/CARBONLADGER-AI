import React, { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Building2,
  Calendar,
  KeyRound,
  Monitor,
  Moon,
  Plus,
  Shield,
  Sun,
  Users,
} from 'lucide-react'
import { useTheme } from '@/contexts/ThemeContext'
import { useToast } from '@/contexts/ToastContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { api, apiOrThrow } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { AuthRequiredBanner } from '@/components/ui/empty-state'

export function Settings() {
  const qc = useQueryClient()
  const toast = useToast()
  const { theme, setTheme } = useTheme()
  const {
    isAuthenticated,
    openAuthModal,
    logout,
    identity,
    selectedOrganization,
    selectedOrgId,
    selectedPeriod,
    members,
    activeRole,
    isAdmin,
    canWrite,
    preferences,
    updatePreferences,
  } = useWorkspace()

  // New organization form
  const [orgName, setOrgName] = useState('')
  const [orgSlug, setOrgSlug] = useState('')
  const [orgCountry, setOrgCountry] = useState('IN')

  // New member form (Admin only)
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState<'analyst' | 'auditor' | 'admin'>('analyst')

  // New reporting period form
  const [periodName, setPeriodName] = useState('')
  const [periodStart, setPeriodStart] = useState('')
  const [periodEnd, setPeriodEnd] = useState('')
  const [coverageFrequency, setCoverageFrequency] = useState('monthly')

  const createOrgMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post('/api/organizations', {
          name: orgName.trim(),
          slug: orgSlug.trim().toLowerCase(),
          country: orgCountry.trim().toUpperCase(),
        }),
      ),
    onSuccess: () => {
      toast.success('Organization created', orgName)
      setOrgName('')
      setOrgSlug('')
      qc.invalidateQueries({ queryKey: ['organizations'] })
    },
    onError: (err) => toast.error('Failed to create organization', (err as Error).message),
  })

  const inviteMemberMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post(`/api/organizations/${selectedOrgId}/members`, {
          email: inviteEmail.trim(),
          role: inviteRole,
        }),
      ),
    onSuccess: () => {
      toast.success('Member added', `${inviteEmail} assigned as ${inviteRole}.`)
      setInviteEmail('')
      qc.invalidateQueries({ queryKey: ['organization-members', selectedOrgId] })
    },
    onError: (err) => toast.error('Member invite failed', (err as Error).message),
  })

  const createPeriodMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post(`/api/organizations/${selectedOrgId}/reporting-periods`, {
          name: periodName.trim(),
          start_date: periodStart,
          end_date: periodEnd,
          coverage_config: { frequency: coverageFrequency, not_applicable_months: [] },
        }),
      ),
    onSuccess: () => {
      toast.success('Reporting period created', periodName)
      setPeriodName('')
      setPeriodStart('')
      setPeriodEnd('')
      qc.invalidateQueries({ queryKey: ['reporting-periods', selectedOrgId] })
    },
    onError: (err) => toast.error('Period creation failed', (err as Error).message),
  })

  const handleCreateOrg = (e: React.FormEvent) => {
    e.preventDefault()
    if (!orgName.trim() || !orgSlug.trim()) return
    createOrgMutation.mutate()
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Settings & Administration</h1>
        <p className="text-sm text-muted-foreground">
          Manage organization profile, RBAC memberships, reporting preferences, theme, and session settings.
        </p>
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Account & Theme */}
        <Card className="cl-card-shadow">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <KeyRound className="h-4 w-4 text-primary" /> Account & Appearance
            </CardTitle>
            <CardDescription>
              Session identity resolved from authenticated JWT; credentials and Nexus API keys remain strictly server-side.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="rounded-lg border bg-muted/30 p-3.5 space-y-1 text-xs">
              <div><strong>Email:</strong> {identity?.email || 'Not signed in'}</div>
              <div><strong>User UUID:</strong> <span className="font-mono">{identity?.sub || '—'}</span></div>
              <div>
                <strong>Active Org Role:</strong>{' '}
                <Badge variant="outline" className="uppercase">{activeRole || 'None'}</Badge>
              </div>
            </div>

            <div>
              <span className="mb-2 block text-xs font-medium text-muted-foreground">Theme Preference</span>
              <div className="flex flex-wrap gap-2">
                {(['light', 'dark', 'system'] as const).map((m) => (
                  <Button
                    key={m}
                    type="button"
                    size="sm"
                    variant={theme === m ? 'default' : 'outline'}
                    onClick={() => setTheme(m)}
                  >
                    {m === 'light' && <Sun className="mr-1.5 h-3.5 w-3.5" />}
                    {m === 'dark' && <Moon className="mr-1.5 h-3.5 w-3.5" />}
                    {m === 'system' && <Monitor className="mr-1.5 h-3.5 w-3.5" />}
                    <span className="capitalize">{m}</span>
                  </Button>
                ))}
              </div>
            </div>

            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={openAuthModal}>
                Update Bearer Token
              </Button>
              {isAuthenticated && (
                <Button variant="destructive" size="sm" onClick={logout}>
                  Sign Out
                </Button>
              )}
            </div>
          </CardContent>
        </Card>

        {/* Units & Notification Preferences */}
        <Card className="cl-card-shadow">
          <CardHeader>
            <CardTitle className="text-base">Display & Notification Preferences</CardTitle>
            <CardDescription>
              UI formatting preferences only — deterministic backend calculations always run in Python Decimal.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="pref-unit" className="mb-1 block text-xs font-medium text-muted-foreground">
                  Display Emissions Unit
                </label>
                <select
                  id="pref-unit"
                  value={preferences.emissionsUnit}
                  onChange={(e) =>
                    updatePreferences({ emissionsUnit: e.target.value as 'tCO2e' | 'kgCO2e' })
                  }
                  className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                >
                  <option value="tCO2e">Tonnes CO2e (tCO2e)</option>
                  <option value="kgCO2e">Kilograms CO2e (kgCO2e)</option>
                </select>
              </div>
              <div>
                <label htmlFor="pref-prec" className="mb-1 block text-xs font-medium text-muted-foreground">
                  Decimal Precision
                </label>
                <select
                  id="pref-prec"
                  value={preferences.decimalPrecision}
                  onChange={(e) =>
                    updatePreferences({ decimalPrecision: Number(e.target.value) as 2 | 4 | 6 })
                  }
                  className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                >
                  <option value={2}>2 decimal places</option>
                  <option value={4}>4 decimal places</option>
                  <option value={6}>6 decimal places</option>
                </select>
              </div>
            </div>

            <div className="space-y-2 text-xs">
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={preferences.notifyGapScan}
                  onChange={(e) => updatePreferences({ notifyGapScan: e.target.checked })}
                />
                Alert on Critical / High Evidence Gaps
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={preferences.notifyApprovalEvents}
                  onChange={(e) => updatePreferences({ notifyApprovalEvents: e.target.checked })}
                />
                Alert on Worksheet Submission & Approval Transitions
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={preferences.notifyStaleWarnings}
                  onChange={(e) => updatePreferences({ notifyStaleWarnings: e.target.checked })}
                />
                Highlight Stale Calculation / Worksheet Warnings
              </label>
            </div>
          </CardContent>
        </Card>

        {/* Organization Profile & Create Org */}
        {isAuthenticated && (
          <Card className="cl-card-shadow">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Building2 className="h-4 w-4 text-primary" /> Organization Profile
              </CardTitle>
              <CardDescription>
                {selectedOrganization
                  ? `${selectedOrganization.name} (${selectedOrganization.slug}) · Country: ${selectedOrganization.country}`
                  : 'Create or select an organization'}
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              {selectedOrganization && (
                <div className="rounded-lg border bg-muted/30 p-3 text-xs space-y-1">
                  <div><strong>ID:</strong> <span className="font-mono">{selectedOrganization.id}</span></div>
                  <div><strong>Legal Name:</strong> {selectedOrganization.name}</div>
                  <div><strong>Country:</strong> {selectedOrganization.country}</div>
                </div>
              )}

              <form onSubmit={handleCreateOrg} className="space-y-3 border-t pt-3">
                <div className="text-xs font-semibold">Create New Organization</div>
                <div className="grid gap-2 sm:grid-cols-3">
                  <input
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    placeholder="Legal name"
                    className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                    required
                  />
                  <input
                    value={orgSlug}
                    onChange={(e) => setOrgSlug(e.target.value)}
                    placeholder="slug-name"
                    pattern="^[a-z0-9-]+$"
                    className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                    required
                  />
                  <input
                    value={orgCountry}
                    onChange={(e) => setOrgCountry(e.target.value)}
                    maxLength={2}
                    placeholder="IN"
                    className="rounded-md border bg-background px-2.5 py-1.5 text-xs uppercase"
                    required
                  />
                </div>
                <Button type="submit" size="sm" disabled={createOrgMutation.isPending}>
                  <Plus className="mr-1.5 h-3.5 w-3.5" /> Create Organization
                </Button>
              </form>
            </CardContent>
          </Card>
        )}

        {/* Reporting Period Preferences */}
        {isAuthenticated && selectedOrgId && (
          <Card className="cl-card-shadow">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Calendar className="h-4 w-4 text-primary" /> Reporting Periods & Coverage
              </CardTitle>
              <CardDescription>
                Active period: {selectedPeriod ? `${selectedPeriod.name} (${selectedPeriod.start_date} – ${selectedPeriod.end_date})` : 'None'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {canWrite ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (!periodName || !periodStart || !periodEnd) return
                    createPeriodMutation.mutate()
                  }}
                  className="space-y-3"
                >
                  <div className="text-xs font-semibold">Create Reporting Period</div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <input
                      value={periodName}
                      onChange={(e) => setPeriodName(e.target.value)}
                      placeholder="e.g. FY 2026"
                      className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                      required
                    />
                    <select
                      value={coverageFrequency}
                      onChange={(e) => setCoverageFrequency(e.target.value)}
                      className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                    >
                      <option value="monthly">Monthly Coverage</option>
                      <option value="quarterly">Quarterly Coverage</option>
                      <option value="annual">Annual Coverage</option>
                    </select>
                    <input
                      type="date"
                      value={periodStart}
                      onChange={(e) => setPeriodStart(e.target.value)}
                      className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                      required
                    />
                    <input
                      type="date"
                      value={periodEnd}
                      onChange={(e) => setPeriodEnd(e.target.value)}
                      className="rounded-md border bg-background px-2.5 py-1.5 text-xs"
                      required
                    />
                  </div>
                  <Button type="submit" size="sm" disabled={createPeriodMutation.isPending}>
                    <Plus className="mr-1.5 h-3.5 w-3.5" /> Add Reporting Period
                  </Button>
                </form>
              ) : (
                <p className="text-xs text-muted-foreground">
                  Creating or editing reporting periods requires Analyst or Admin permissions.
                </p>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      {/* User & Role Management */}
      {isAuthenticated && selectedOrgId && (
        <Card className="cl-card-shadow">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Users className="h-4 w-4 text-primary" /> Organization Members & RBAC
            </CardTitle>
            <CardDescription>
              Authoritative roles are stored and enforced server-side (`admin`, `analyst`, `auditor`).
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="divide-y rounded-lg border">
              {members.map((m) => (
                <div key={m.id} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                  <div>
                    <div className="font-medium">{m.email || m.user_id}</div>
                    {m.full_name && <div className="text-muted-foreground">{m.full_name}</div>}
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={m.role === 'admin' ? 'default' : 'secondary'} className="uppercase">
                      {m.role}
                    </Badge>
                    <Badge variant="outline">{m.status}</Badge>
                  </div>
                </div>
              ))}
            </div>

            {isAdmin ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (!inviteEmail.trim()) return
                  inviteMemberMutation.mutate()
                }}
                className="flex flex-wrap items-end gap-2 pt-2 border-t"
              >
                <div className="flex-1 min-w-[220px]">
                  <label htmlFor="invite-email" className="mb-1 block text-xs font-medium text-muted-foreground">
                    Add Member by Email
                  </label>
                  <input
                    id="invite-email"
                    type="email"
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="colleague@company.com"
                    className="w-full rounded-md border bg-background px-3 py-1.5 text-xs"
                    required
                  />
                </div>
                <div>
                  <label htmlFor="invite-role" className="mb-1 block text-xs font-medium text-muted-foreground">
                    Role
                  </label>
                  <select
                    id="invite-role"
                    value={inviteRole}
                    onChange={(e) => setInviteRole(e.target.value as 'analyst' | 'auditor' | 'admin')}
                    className="rounded-md border bg-background px-3 py-1.5 text-xs"
                  >
                    <option value="analyst">Analyst</option>
                    <option value="auditor">Auditor</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
                <Button type="submit" size="sm" disabled={inviteMemberMutation.isPending}>
                  Add Member
                </Button>
              </form>
            ) : (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Shield className="h-3.5 w-3.5" />
                Only organization Admins can invite members or assign roles.
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
