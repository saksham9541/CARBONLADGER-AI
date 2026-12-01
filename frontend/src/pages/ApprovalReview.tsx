import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  FileCheck2,
  History,
  KeyRound,
  Lock,
  Plus,
  RotateCcw,
  Send,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { OrganizationItem } from '@/types/ledger'
import type { ReportingPeriodItem } from '@/types/factorsAndCalculations'
import type {
  WorksheetApprovalHistoryResponse,
  WorksheetApprovalStatusResponse,
  WorksheetVersionSummary,
} from '@/types/workflow'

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
  const [tokenInput, setTokenInput] = useState<string>(getAuthToken() || '')
  const [authRequired, setAuthRequired] = useState<boolean>(false)
  const [organizations, setOrganizations] = useState<OrganizationItem[]>([])
  const [selectedOrgId, setSelectedOrgId] = useState<string>('')
  const [periods, setPeriods] = useState<ReportingPeriodItem[]>([])
  const [selectedPeriodId, setSelectedPeriodId] = useState<string>('')
  const [selectedWorksheetId, setSelectedWorksheetId] = useState<string>('')

  const [approvalStatus, setApprovalStatus] = useState<WorksheetApprovalStatusResponse | null>(null)
  const [history, setHistory] = useState<WorksheetApprovalHistoryResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  const [pendingAction, setPendingAction] = useState<PendingAction>(null)
  const [actionNote, setActionNote] = useState<string>('')
  const [submitting, setSubmitting] = useState<boolean>(false)

  const loadOrganizations = useCallback(async () => {
    setLoading(true)
    const res = await api.get<OrganizationItem[]>('/organizations')
    if (res.status === 401) {
      setAuthRequired(true)
      setLoading(false)
      return
    }
    setAuthRequired(false)
    if (res.data && res.data.length > 0) {
      setOrganizations(res.data)
      if (!selectedOrgId) setSelectedOrgId(res.data[0].id)
    }
    setLoading(false)
  }, [selectedOrgId])

  const loadPeriods = useCallback(async (orgId: string) => {
    if (!orgId) return
    const res = await api.get<ReportingPeriodItem[]>(`/organizations/${orgId}/reporting-periods`)
    if (res.data) {
      setPeriods(res.data)
      if (res.data.length > 0 && !selectedPeriodId) {
        setSelectedPeriodId(res.data[0].id)
      }
    }
  }, [selectedPeriodId])

  const loadWorkflowData = useCallback(async () => {
    const targetId = selectedWorksheetId || selectedPeriodId
    if (!targetId) return
    setLoading(true)
    const [statusRes, histRes] = await Promise.all([
      api.get<WorksheetApprovalStatusResponse>(`/worksheets/${targetId}/approval-status`),
      api.get<WorksheetApprovalHistoryResponse>(`/worksheets/${targetId}/approval-history`),
    ])
    if (statusRes.status === 401) {
      setAuthRequired(true)
    } else if (statusRes.data) {
      setApprovalStatus(statusRes.data)
      if (!selectedWorksheetId) {
        setSelectedWorksheetId(statusRes.data.worksheet.id)
      }
    } else if (statusRes.error) {
      setBanner({ type: 'error', text: statusRes.error })
    }
    if (histRes.data) {
      setHistory(histRes.data)
    }
    setLoading(false)
  }, [selectedPeriodId, selectedWorksheetId])

  useEffect(() => {
    loadOrganizations()
  }, [loadOrganizations])

  useEffect(() => {
    if (selectedOrgId) loadPeriods(selectedOrgId)
  }, [selectedOrgId, loadPeriods])

  useEffect(() => {
    if (selectedPeriodId) loadWorkflowData()
  }, [selectedPeriodId, selectedWorksheetId, loadWorkflowData])

  const handleSaveToken = () => {
    setAuthToken(tokenInput)
    setAuthRequired(false)
    loadOrganizations()
  }

  const handleCreateNewVersion = async () => {
    if (!selectedPeriodId) return
    const res = await api.post<WorksheetVersionSummary>(`/worksheets/${selectedPeriodId}/versions`, {})
    if (res.data) {
      setSelectedWorksheetId(res.data.id)
      setBanner({ type: 'success', text: `Created new Draft Worksheet v${res.data.version_number}.` })
    } else {
      setBanner({ type: 'error', text: res.error || 'Failed to create worksheet version' })
    }
  }

  const executeWorkflowAction = async () => {
    if (!approvalStatus || !pendingAction) return
    const wsId = approvalStatus.worksheet.id
    let body: Record<string, unknown> = {}
    if (pendingAction === 'submit') {
      body = { note: actionNote.trim() || undefined }
    } else if (pendingAction === 'reject') {
      body = { reason: actionNote.trim() }
    } else if (pendingAction === 'request-changes') {
      body = { comment: actionNote.trim() }
    } else {
      body = { comment: actionNote.trim() || undefined }
    }

    setSubmitting(true)
    const res = await api.post<WorksheetVersionSummary>(`/worksheets/${wsId}/${pendingAction}`, body)
    setSubmitting(false)
    if (res.data) {
      setPendingAction(null)
      setActionNote('')
      setBanner({
        type: 'success',
        text: `Workflow transitioned to ${res.data.workflow_status}.`,
      })
      loadWorkflowData()
    } else {
      setBanner({ type: 'error', text: res.error || `Action '${pendingAction}' failed` })
    }
  }

  const ws = approvalStatus?.worksheet
  const gate = approvalStatus?.gate
  const snapshotResults = Array.isArray(ws?.snapshot_data?.calculation_results)
    ? (ws.snapshot_data.calculation_results as Array<Record<string, unknown>>)
    : []

  const requiresMandatoryReason = pendingAction === 'request-changes' || pendingAction === 'reject'

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Audit & Approval Center</h1>
          <p className="text-sm text-muted-foreground">
            Separation-of-duties review queue, immutable calculation snapshots, and formal reporting sign-off.
          </p>
        </div>
        {selectedPeriodId && (
          <Button variant="outline" size="sm" onClick={handleCreateNewVersion}>
            <Plus className="mr-1.5 h-4 w-4" /> New Draft Version
          </Button>
        )}
      </div>

      {authRequired && (
        <Card className="border-amber-300 bg-amber-50/70">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <KeyRound className="h-4 w-4" /> Authentication Token Required
            </CardTitle>
            <CardDescription>
              Provide a valid Bearer JWT to inspect or execute worksheet approval transitions.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex gap-2">
            <input
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Bearer token…"
              className="flex-1 rounded-md border bg-background px-3 py-1.5 text-sm"
            />
            <Button size="sm" onClick={handleSaveToken}>Save Token</Button>
          </CardContent>
        </Card>
      )}

      {banner && (
        <div
          className={`flex items-center justify-between rounded-lg border px-4 py-3 text-sm ${
            banner.type === 'success'
              ? 'border-green-300 bg-green-50 text-green-900'
              : 'border-red-300 bg-red-50 text-red-900'
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)} className="ml-4 opacity-70 hover:opacity-100">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Selectors */}
      <Card>
        <CardContent className="flex flex-wrap items-end gap-4 pt-6">
          <div className="min-w-[200px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Organization</label>
            <select
              value={selectedOrgId}
              onChange={(e) => {
                setSelectedOrgId(e.target.value)
                setSelectedPeriodId('')
                setSelectedWorksheetId('')
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>{org.name}</option>
              ))}
            </select>
          </div>

          <div className="min-w-[230px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Reporting Period</label>
            <select
              value={selectedPeriodId}
              onChange={(e) => {
                setSelectedPeriodId(e.target.value)
                setSelectedWorksheetId('')
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {periods.map((p) => (
                <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
              ))}
            </select>
          </div>

          {approvalStatus && approvalStatus.available_versions.length > 0 && (
            <div className="min-w-[220px]">
              <label className="mb-1 block text-xs font-medium text-muted-foreground">Worksheet Version</label>
              <select
                value={selectedWorksheetId}
                onChange={(e) => setSelectedWorksheetId(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                {approvalStatus.available_versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    v{v.version_number} — {v.workflow_status}{v.is_stale ? ' (STALE)' : ''}
                  </option>
                ))}
              </select>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Stale Alert */}
      {ws?.is_stale && (
        <div className="flex items-start gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900">
          <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600 mt-0.5" />
          <div>
            <div className="font-semibold">Worksheet Marked Stale</div>
            <div className="text-xs mt-0.5">
              {ws.stale_reason || 'Underlying activities, factors, or gap resolutions changed after submission.'} Re-run calculations and re-submit before approval.
            </div>
          </div>
        </div>
      )}

      {loading ? (
        <div className="py-12 text-center text-sm text-muted-foreground">Loading approval workspace…</div>
      ) : ws && gate ? (
        <>
          {/* Summary & Workflow Controls */}
          <div className="grid gap-4 lg:grid-cols-4">
            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Workflow Status (v{ws.version_number})</CardDescription>
                <div className="pt-1">
                  <WorkflowBadge status={ws.workflow_status} isStale={ws.is_stale} />
                </div>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                SoD Enforced: {ws.enforce_separation_of_duties ? 'Yes (Submitter ≠ Auditor)' : 'No'}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Total Inventory Emissions</CardDescription>
                <CardTitle className="text-2xl">{Number(ws.total_emissions_t_co2e).toFixed(4)} tCO2e</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                S1: {Number(ws.scope1_t_co2e).toFixed(2)} • S2: {Number(ws.scope2_t_co2e).toFixed(2)} • S3: {Number(ws.scope3_t_co2e).toFixed(2)}
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Approval Gate Status</CardDescription>
                <CardTitle className={`text-xl ${gate.can_approve ? 'text-green-700' : 'text-red-600'}`}>
                  {gate.can_approve ? 'Ready for Sign-Off' : 'Blocked by Gaps'}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {gate.blocking_critical_count} Critical • {gate.blocking_high_count} Unresolved High
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-2">
                <CardDescription>Evidence Coverage</CardDescription>
                <CardTitle className="text-2xl">{approvalStatus.coverage.coverage_pct}%</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {approvalStatus.coverage.covered_buckets}/{approvalStatus.coverage.applicable_buckets} intervals covered
              </CardContent>
            </Card>
          </div>

          {/* Workflow Transition Action Bar */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldCheck className="h-4 w-4 text-primary" /> Verification & Sign-Off Controls
              </CardTitle>
              <CardDescription>
                Server-side RBAC and separation-of-duties enforce authorized role transitions.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-wrap gap-2.5">
              {['DRAFT', 'GAP_REVIEW', 'CHANGES_REQUESTED'].includes(ws.workflow_status) && (
                <Button
                  size="sm"
                  disabled={!gate.can_approve}
                  onClick={() => {
                    setPendingAction('submit')
                    setActionNote('')
                  }}
                >
                  <Send className="mr-1.5 h-4 w-4" /> Submit for Auditor Review
                </Button>
              )}

              {ws.workflow_status === 'SUBMITTED' && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setPendingAction('accept-review')
                    setActionNote('')
                  }}
                >
                  <ClipboardCheck className="mr-1.5 h-4 w-4" /> Accept for Review
                </Button>
              )}

              {['SUBMITTED', 'UNDER_REVIEW'].includes(ws.workflow_status) && (
                <>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setPendingAction('request-changes')
                      setActionNote('')
                    }}
                  >
                    <RotateCcw className="mr-1.5 h-4 w-4" /> Request Changes
                  </Button>
                  <Button
                    size="sm"
                    disabled={!gate.can_approve || ws.is_stale}
                    onClick={() => {
                      setPendingAction('approve')
                      setActionNote('')
                    }}
                  >
                    <CheckCircle2 className="mr-1.5 h-4 w-4" /> Approve Worksheet
                  </Button>
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => {
                      setPendingAction('reject')
                      setActionNote('')
                    }}
                  >
                    <XCircle className="mr-1.5 h-4 w-4" /> Reject
                  </Button>
                </>
              )}

              {ws.workflow_status === 'APPROVED' && (
                <Button
                  size="sm"
                  disabled={ws.is_stale}
                  onClick={() => {
                    setPendingAction('finalize')
                    setActionNote('')
                  }}
                >
                  <Lock className="mr-1.5 h-4 w-4" /> Finalize & Lock Snapshot
                </Button>
              )}

              {ws.workflow_status === 'FINALIZED' && (
                <div className="flex items-center gap-2 text-xs text-green-700 font-medium">
                  <Lock className="h-4 w-4" />
                  Permanently finalized and locked for regulatory audit reporting.
                </div>
              )}
            </CardContent>
          </Card>

          {/* Immutable Snapshot Preview */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <FileCheck2 className="h-4 w-4 text-primary" /> Worksheet Snapshot Evidence & Calculations
              </CardTitle>
              <CardDescription>
                {ws.snapshot_data
                  ? `Frozen at ${String(ws.snapshot_data.snapshot_captured_at || '')}`
                  : 'Snapshot will freeze when submitted for auditor review.'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {snapshotResults.length === 0 ? (
                <div className="text-sm text-muted-foreground py-4">
                  No frozen calculation lines in this version snapshot yet.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b text-muted-foreground uppercase">
                        <th className="py-2 pr-3">Scope</th>
                        <th className="py-2 pr-3">Activity Qty</th>
                        <th className="py-2 pr-3">Emission Factor</th>
                        <th className="py-2 pr-3">Formula</th>
                        <th className="py-2 pr-3">Source Locator</th>
                        <th className="py-2 text-right">tCO2e</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {snapshotResults.map((row, idx) => (
                        <tr key={String(row.id || idx)}>
                          <td className="py-2 pr-3 font-medium">{String(row.scope || '—')}</td>
                          <td className="py-2 pr-3">
                            {String(row.activity_quantity || '—')} {String(row.activity_unit || '')}
                          </td>
                          <td className="py-2 pr-3">
                            {String(row.factor_name || '—')} ({String(row.factor_version || '')})
                          </td>
                          <td className="py-2 pr-3 font-mono">{String(row.formula || '—')}</td>
                          <td className="py-2 pr-3 font-mono">{String(row.source_locator || '—')}</td>
                          <td className="py-2 text-right font-semibold">{String(row.emissions_t_co2e || '0')}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardContent>
          </Card>

          {/* Approval Decision & Workflow Audit Timeline */}
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <History className="h-4 w-4 text-primary" /> Approval Decisions & Audit Trail
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {!history || (history.decisions.length === 0 && history.events.length === 0) ? (
                <div className="text-xs text-muted-foreground">No workflow transitions recorded yet.</div>
              ) : (
                <div className="space-y-2.5">
                  {history.decisions.map((d) => (
                    <div key={d.id} className="rounded-lg border p-3 text-xs">
                      <div className="flex items-center justify-between font-semibold">
                        <span>
                          {d.action} ({d.from_status} → {d.to_status}) • Role: {d.actor_role || 'system'}
                        </span>
                        <span className="text-muted-foreground font-normal">
                          {new Date(d.created_at).toLocaleString()}
                        </span>
                      </div>
                      {(d.comment || d.reason) && (
                        <p className="mt-1 text-muted-foreground">{d.comment || d.reason}</p>
                      )}
                    </div>
                  ))}
                  {history.events.slice(0, 12).map((ev) => (
                    <div key={ev.id} className="rounded-md bg-muted/40 px-3 py-2 text-xs flex items-center justify-between gap-4">
                      <div>
                        <span className="font-mono font-medium">{ev.event_type}</span>: {ev.message}
                      </div>
                      <span className="text-muted-foreground whitespace-nowrap">
                        {new Date(ev.created_at).toLocaleString()}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}

      {/* Confirmation Modal */}
      {pendingAction && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md rounded-xl border bg-background p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold capitalize">Confirm {pendingAction.replace(/-/g, ' ')}</h2>
              <button onClick={() => setPendingAction(null)} className="rounded p-1 hover:bg-muted">
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-xs text-muted-foreground">
              This workflow decision will be permanently written to the CarbonLedger audit log.
            </p>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                {requiresMandatoryReason ? 'Comment / Reason (Required)' : 'Audit Comment (Optional)'}
              </label>
              <textarea
                rows={3}
                value={actionNote}
                onChange={(e) => setActionNote(e.target.value)}
                placeholder="Enter verification notes or rejection/change-request reasoning…"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setPendingAction(null)}>Cancel</Button>
              <Button
                variant={pendingAction === 'reject' ? 'destructive' : 'default'}
                size="sm"
                disabled={submitting || (requiresMandatoryReason && actionNote.trim().length < 3)}
                onClick={executeWorkflowAction}
              >
                {submitting ? 'Processing…' : 'Confirm Action'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
