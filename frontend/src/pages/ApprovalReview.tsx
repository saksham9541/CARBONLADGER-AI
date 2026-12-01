import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  BookOpen,
  Calculator,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileCheck2,
  FlaskConical,
  History,
  Lock,
  Plus,
  RotateCcw,
  Send,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useToast } from '@/contexts/ToastContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import {
  useFactorSets,
  usePeriodGaps,
  useWorksheetApprovalHistory,
  useWorksheetApprovalStatus,
} from '@/hooks/useCarbonQueries'
import { api, apiOrThrow } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { ConfirmDialog } from '@/components/ui/dialog'
import { AuthRequiredBanner, ErrorState } from '@/components/ui/empty-state'
import { KpiGridSkeleton } from '@/components/ui/skeleton'
import type { WorksheetVersionSummary } from '@/types/workflow'

function WorkflowBadge({ status, isStale }: { status: string; isStale: boolean }) {
  if (isStale) {
    return (
      <Badge variant="warning" className="gap-1">
        <AlertTriangle className="h-3 w-3" /> {status} (STALE)
      </Badge>
    )
  }
  switch (status) {
    case 'FINALIZED':
      return (
        <Badge variant="success" className="gap-1">
          <Lock className="h-3 w-3" /> FINALIZED
        </Badge>
      )
    case 'APPROVED':
      return (
        <Badge variant="success" className="gap-1">
          <CheckCircle2 className="h-3 w-3" /> APPROVED
        </Badge>
      )
    case 'SUBMITTED':
    case 'UNDER_REVIEW':
      return (
        <Badge variant="default" className="gap-1">
          <Clock className="h-3 w-3" /> {status.replace(/_/g, ' ')}
        </Badge>
      )
    case 'CHANGES_REQUESTED':
      return (
        <Badge variant="warning" className="gap-1">
          <RotateCcw className="h-3 w-3" /> CHANGES REQUESTED
        </Badge>
      )
    case 'REJECTED':
      return (
        <Badge variant="destructive" className="gap-1">
          <XCircle className="h-3 w-3" /> REJECTED
        </Badge>
      )
    default:
      return <Badge variant="secondary">{status}</Badge>
  }
}

type PendingAction =
  | 'submit'
  | 'accept-review'
  | 'request-changes'
  | 'approve'
  | 'reject'
  | 'finalize'
  | null

export function ApprovalReview() {
  const qc = useQueryClient()
  const toast = useToast()
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrgId,
    periods,
    selectedPeriodId,
    setSelectedPeriodId,
    canWrite,
    canAudit,
    activeRole,
    identity,
    preferences,
  } = useWorkspace()

  const [selectedWorksheetId, setSelectedWorksheetId] = useState<string>('')
  const [pendingAction, setPendingAction] = useState<PendingAction>(null)
  const [actionNote, setActionNote] = useState<string>('')

  const targetId = selectedWorksheetId || selectedPeriodId
  const statusQuery = useWorksheetApprovalStatus(targetId)
  const historyQuery = useWorksheetApprovalHistory(targetId)
  const gapsQuery = usePeriodGaps(selectedPeriodId)
  const factorSetsQuery = useFactorSets(selectedOrgId, true)

  const createVersionMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(api.post<WorksheetVersionSummary>(`/api/worksheets/${selectedPeriodId}/versions`, {})),
    onSuccess: (created) => {
      setSelectedWorksheetId(created.id)
      toast.success('New draft version', `Created Worksheet v${created.version_number}.`)
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
      qc.invalidateQueries({ queryKey: ['period-worksheets'] })
    },
    onError: (err) => toast.error('Version creation failed', (err as Error).message),
  })

  const workflowActionMutation = useMutation({
    mutationFn: () => {
      const wsId = statusQuery.data?.worksheet.id
      if (!wsId || !pendingAction) throw new Error('No active worksheet selected')
      let body: Record<string, unknown> = {}
      if (pendingAction === 'submit') body = { note: actionNote.trim() || undefined }
      else if (pendingAction === 'reject') body = { reason: actionNote.trim() }
      else if (pendingAction === 'request-changes') body = { comment: actionNote.trim() }
      else body = { comment: actionNote.trim() || undefined }

      return apiOrThrow(api.post<WorksheetVersionSummary>(`/api/worksheets/${wsId}/${pendingAction}`, body))
    },
    onSuccess: (updated) => {
      toast.success('Workflow updated', `Worksheet v${updated.version_number} is now ${updated.workflow_status}.`)
      setPendingAction(null)
      setActionNote('')
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
      qc.invalidateQueries({ queryKey: ['worksheet-history'] })
      qc.invalidateQueries({ queryKey: ['period-worksheets'] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
    },
    onError: (err) => toast.error('Transition blocked', (err as Error).message),
  })

  const approvalStatus = statusQuery.data
  const ws = approvalStatus?.worksheet
  const gate = approvalStatus?.gate
  const history = historyQuery.data

  const snapshotResults = Array.isArray(ws?.snapshot_data?.calculation_results)
    ? (ws.snapshot_data.calculation_results as Array<Record<string, unknown>>)
    : []

  const isSameSubmitter = Boolean(
    ws?.enforce_separation_of_duties &&
      ws?.submitted_by &&
      identity?.sub &&
      ws.submitted_by === identity.sub,
  )

  const documentedExceptions = (gapsQuery.data?.gaps ?? []).filter(
    (g) => g.status === 'DOCUMENTED_EXCEPTION',
  )
  const unresolvedGaps = (gapsQuery.data?.gaps ?? []).filter(
    (g) => g.status === 'OPEN' || g.status === 'REOPENED',
  )

  const requiresMandatoryReason = pendingAction === 'request-changes' || pendingAction === 'reject'

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Approvals & Audit Sign-Off</h1>
          <p className="text-sm text-muted-foreground">
            {activeRole === 'auditor'
              ? 'Auditor view: inspect coverage, exceptions, factor versions, and calculation snapshots before approving or requesting changes.'
              : 'Analyst & Reviewer workspace: manage gap readiness, submit worksheet snapshots, and track formal sign-off history.'}
          </p>
        </div>
        {isAuthenticated && selectedPeriodId && canWrite && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => createVersionMutation.mutate()}
            disabled={createVersionMutation.isPending}
          >
            <Plus className="mr-1.5 h-3.5 w-3.5" /> New Draft Version
          </Button>
        )}
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && (
        <>
          {/* Period & Version Controls */}
          <Card className="cl-card-shadow">
            <CardContent className="flex flex-wrap items-end gap-4 pt-5">
              <div className="min-w-[220px]">
                <label className="mb-1 block text-xs font-medium text-muted-foreground">Reporting Period</label>
                <select
                  value={selectedPeriodId}
                  onChange={(e) => {
                    setSelectedPeriodId(e.target.value)
                    setSelectedWorksheetId('')
                  }}
                  className="w-full rounded-md border bg-background px-3 py-1.5 text-xs"
                >
                  {periods.map((p) => (
                    <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
                  ))}
                </select>
              </div>

              {approvalStatus && approvalStatus.available_versions.length > 0 && (
                <div className="min-w-[240px]">
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">Worksheet Version</label>
                  <select
                    value={ws?.id || ''}
                    onChange={(e) => setSelectedWorksheetId(e.target.value)}
                    className="w-full rounded-md border bg-background px-3 py-1.5 text-xs"
                  >
                    {approvalStatus.available_versions.map((v) => (
                      <option key={v.id} value={v.id}>
                        v{v.version_number} — {v.workflow_status}{v.is_stale ? ' (STALE)' : ''}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div className="ml-auto flex flex-wrap gap-2">
                <Button variant="outline" size="sm" asChild>
                  <Link to="/ledger"><BookOpen className="mr-1.5 h-3.5 w-3.5" /> Ledger</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link to="/calculations"><Calculator className="mr-1.5 h-3.5 w-3.5" /> Calculations</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link to="/factors"><FlaskConical className="mr-1.5 h-3.5 w-3.5" /> Factors</Link>
                </Button>
              </div>
            </CardContent>
          </Card>

          {ws?.is_stale && (
            <div className="flex items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
              <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
              <div>
                <div className="font-semibold text-sm">Worksheet Marked Stale</div>
                <p className="mt-0.5">
                  {ws.stale_reason || 'Underlying ledger data, emission factors, or gaps changed after submission.'} Approval and finalization remain blocked until recalculated and re-submitted.
                </p>
              </div>
            </div>
          )}

          {statusQuery.isError && (
            <ErrorState message={(statusQuery.error as Error).message} onRetry={() => statusQuery.refetch()} />
          )}

          {statusQuery.isLoading && <KpiGridSkeleton count={4} />}

          {ws && gate && (
            <>
              {/* KPI Row */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Workflow State (v{ws.version_number})</CardDescription>
                    <div className="pt-1">
                      <WorkflowBadge status={ws.workflow_status} isStale={ws.is_stale} />
                    </div>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    SoD: {ws.enforce_separation_of_duties ? 'Submitter ≠ Auditor' : 'Standard'}
                  </CardContent>
                </Card>

                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Total Inventory CO2e</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {Number(ws.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    S1: {Number(ws.scope1_t_co2e).toFixed(2)} · S2: {Number(ws.scope2_t_co2e).toFixed(2)} · S3: {Number(ws.scope3_t_co2e).toFixed(2)}
                  </CardContent>
                </Card>

                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Approval Gate</CardDescription>
                    <CardTitle className={`text-lg ${gate.can_approve ? 'text-emerald-700 dark:text-emerald-400' : 'text-red-600'}`}>
                      {gate.can_approve ? 'Eligible for Sign-Off' : 'Blocked by Gaps'}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    {gate.blocking_critical_count} critical · {gate.blocking_high_count} high unresolved
                  </CardContent>
                </Card>

                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Evidence Coverage & Exceptions</CardDescription>
                    <CardTitle className="text-2xl">{approvalStatus.coverage.coverage_pct}%</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    {documentedExceptions.length} documented exception(s) · {unresolvedGaps.length} open gap(s)
                  </CardContent>
                </Card>
              </div>

              {/* Action Controls */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-3">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <ShieldCheck className="h-4 w-4 text-primary" /> Workflow Transitions
                  </CardTitle>
                  <CardDescription>
                    Enforced server-side via RBAC and separation of duties. Confirmation required on every action.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  {isSameSubmitter && ['SUBMITTED', 'UNDER_REVIEW', 'APPROVED'].includes(ws.workflow_status) && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                      Separation of duties active: because you submitted this worksheet, another Auditor or Admin must review, approve, or finalize it.
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2">
                    {canWrite && ['DRAFT', 'GAP_REVIEW', 'CHANGES_REQUESTED'].includes(ws.workflow_status) && (
                      <Button
                        size="sm"
                        disabled={!gate.can_approve}
                        onClick={() => {
                          setPendingAction('submit')
                          setActionNote('')
                        }}
                      >
                        <Send className="mr-1.5 h-3.5 w-3.5" /> Submit for Auditor Review
                      </Button>
                    )}

                    {canAudit && ws.workflow_status === 'SUBMITTED' && (
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={isSameSubmitter}
                        onClick={() => {
                          setPendingAction('accept-review')
                          setActionNote('')
                        }}
                      >
                        <ClipboardCheck className="mr-1.5 h-3.5 w-3.5" /> Accept Review
                      </Button>
                    )}

                    {canAudit && ['SUBMITTED', 'UNDER_REVIEW'].includes(ws.workflow_status) && (
                      <>
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={isSameSubmitter}
                          onClick={() => {
                            setPendingAction('request-changes')
                            setActionNote('')
                          }}
                        >
                          <RotateCcw className="mr-1.5 h-3.5 w-3.5" /> Request Changes
                        </Button>
                        <Button
                          size="sm"
                          disabled={isSameSubmitter || !gate.can_approve || ws.is_stale}
                          onClick={() => {
                            setPendingAction('approve')
                            setActionNote('')
                          }}
                        >
                          <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" /> Approve Worksheet
                        </Button>
                        <Button
                          variant="destructive"
                          size="sm"
                          disabled={isSameSubmitter}
                          onClick={() => {
                            setPendingAction('reject')
                            setActionNote('')
                          }}
                        >
                          <XCircle className="mr-1.5 h-3.5 w-3.5" /> Reject
                        </Button>
                      </>
                    )}

                    {canAudit && ws.workflow_status === 'APPROVED' && (
                      <Button
                        size="sm"
                        disabled={isSameSubmitter || ws.is_stale}
                        onClick={() => {
                          setPendingAction('finalize')
                          setActionNote('')
                        }}
                      >
                        <Lock className="mr-1.5 h-3.5 w-3.5" /> Finalize & Lock Snapshot
                      </Button>
                    )}

                    {ws.workflow_status === 'FINALIZED' && (
                      <div className="flex items-center gap-2 text-xs font-medium text-emerald-700 dark:text-emerald-400">
                        <Lock className="h-4 w-4" /> Permanently finalized and immutable.
                      </div>
                    )}
                  </div>
                </CardContent>
              </Card>

              {/* Auditor Context: Factor Versions + Documented Exceptions */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Emission Factor Versions</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs">
                    {(factorSetsQuery.data?.items ?? []).length === 0 ? (
                      <p className="text-muted-foreground">No factor sets loaded.</p>
                    ) : (
                      <div className="divide-y">
                        {factorSetsQuery.data!.items.slice(0, 5).map((fs) => (
                          <div key={fs.id} className="py-2 flex items-center justify-between gap-2">
                            <div>
                              <span className="font-medium">{fs.set_name}</span> (v{fs.version} · {fs.geography})
                            </div>
                            <Badge variant={fs.approval_status === 'approved' ? 'success' : 'secondary'}>
                              {fs.approval_status}
                            </Badge>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>

                <Card className="cl-card-shadow">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Documented Exceptions & Open Gaps</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs">
                    {documentedExceptions.length === 0 && unresolvedGaps.length === 0 ? (
                      <p className="text-muted-foreground">Zero exceptions or open gaps.</p>
                    ) : (
                      <div className="divide-y">
                        {[...unresolvedGaps, ...documentedExceptions].slice(0, 5).map((g) => (
                          <div key={g.id} className="py-2 flex items-center justify-between gap-2">
                            <span className="truncate font-medium">{g.title}</span>
                            <Badge variant={g.status === 'DOCUMENTED_EXCEPTION' ? 'outline' : 'warning'}>
                              {g.status}
                            </Badge>
                          </div>
                        ))}
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>

              {/* Immutable Snapshot Preview */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <FileCheck2 className="h-4 w-4 text-primary" /> Frozen Worksheet Snapshot Lines
                  </CardTitle>
                  <CardDescription>
                    {ws.snapshot_data
                      ? `Frozen at ${String(ws.snapshot_data.snapshot_captured_at || '')}`
                      : 'Snapshot freezes automatically on submission.'}
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {snapshotResults.length === 0 ? (
                    <p className="text-xs text-muted-foreground py-2">No frozen calculation lines yet.</p>
                  ) : (
                    <ResponsiveTable>
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                            <th className="py-2 px-3">Scope</th>
                            <th className="py-2 px-3">Activity</th>
                            <th className="py-2 px-3">Factor</th>
                            <th className="py-2 px-3">Formula</th>
                            <th className="py-2 px-3">Source Locator</th>
                            <th className="py-2 px-3 text-right">tCO2e</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y">
                          {snapshotResults.map((row, idx) => (
                            <tr key={String(row.id || idx)}>
                              <td className="py-2 px-3 font-medium">{String(row.scope || '—')}</td>
                              <td className="py-2 px-3">{String(row.activity_quantity || '—')} {String(row.activity_unit || '')}</td>
                              <td className="py-2 px-3">{String(row.factor_name || '—')} ({String(row.factor_version || '')})</td>
                              <td className="py-2 px-3 font-mono">{String(row.formula || '—')}</td>
                              <td className="py-2 px-3 font-mono">{String(row.source_locator || '—')}</td>
                              <td className="py-2 px-3 text-right font-semibold">{String(row.emissions_t_co2e || '0')}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </ResponsiveTable>
                  )}
                </CardContent>
              </Card>

              {/* Audit History */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-2">
                  <CardTitle className="flex items-center gap-2 text-base">
                    <History className="h-4 w-4 text-primary" /> Decisions & Workflow Timeline
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-2.5 text-xs">
                  {!history || (history.decisions.length === 0 && history.events.length === 0) ? (
                    <p className="text-muted-foreground">No decisions or events recorded yet.</p>
                  ) : (
                    <>
                      {history.decisions.map((d) => (
                        <div key={d.id} className="rounded-lg border p-3">
                          <div className="flex items-center justify-between font-semibold">
                            <span>{d.action}: {d.from_status} → {d.to_status} ({d.actor_role || 'user'})</span>
                            <span className="text-muted-foreground font-normal">{new Date(d.created_at).toLocaleString()}</span>
                          </div>
                          {(d.comment || d.reason) && (
                            <p className="mt-1 text-muted-foreground">{d.comment || d.reason}</p>
                          )}
                        </div>
                      ))}
                      {history.events.slice(0, 10).map((ev) => (
                        <div key={ev.id} className="flex items-center justify-between gap-3 rounded-md bg-muted/40 px-3 py-2">
                          <span><strong className="font-mono">{ev.event_type}</strong>: {ev.message}</span>
                          <span className="text-muted-foreground whitespace-nowrap">{new Date(ev.created_at).toLocaleString()}</span>
                        </div>
                      ))}
                    </>
                  )}
                </CardContent>
              </Card>
            </>
          )}
        </>
      )}

      {/* Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(pendingAction)}
        onClose={() => setPendingAction(null)}
        onConfirm={() => workflowActionMutation.mutate()}
        title={`Confirm ${pendingAction ? pendingAction.replace(/-/g, ' ') : ''}`}
        description="This action updates the immutable workflow state and writes a permanent audit event."
        confirmLabel="Confirm Action"
        confirmVariant={pendingAction === 'reject' ? 'destructive' : 'default'}
        loading={workflowActionMutation.isPending}
        confirmDisabled={requiresMandatoryReason && actionNote.trim().length < 3}
      >
        <div>
          <label htmlFor="wf-action-note" className="mb-1 block text-xs font-medium text-muted-foreground">
            {requiresMandatoryReason ? 'Comment / Reason (Required)' : 'Audit Note (Optional)'}
          </label>
          <textarea
            id="wf-action-note"
            rows={3}
            value={actionNote}
            onChange={(e) => setActionNote(e.target.value)}
            placeholder="Document rationale or audit remarks…"
            className="w-full rounded-md border bg-background px-3 py-2 text-sm"
          />
        </div>
      </ConfirmDialog>
    </div>
  )
}
