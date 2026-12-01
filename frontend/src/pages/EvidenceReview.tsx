import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertOctagon,
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  FileWarning,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Upload,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useToast } from '@/contexts/ToastContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { useGapDetail, usePeriodGaps, useScanGapsMutation } from '@/hooks/useCarbonQueries'
import { api, apiOrThrow } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { Dialog } from '@/components/ui/dialog'
import { AuthRequiredBanner, EmptyState, ErrorState } from '@/components/ui/empty-state'
import { TableSkeleton } from '@/components/ui/skeleton'
import type { CoverageBucket, EvidenceGap, EvidenceGapDetail } from '@/types/workflow'

function SeverityBadge({ severity }: { severity: string }) {
  switch (severity) {
    case 'CRITICAL':
      return (
        <Badge variant="destructive" className="gap-1">
          <AlertOctagon className="h-3 w-3" /> CRITICAL
        </Badge>
      )
    case 'HIGH':
      return (
        <Badge variant="warning" className="gap-1">
          <AlertTriangle className="h-3 w-3" /> HIGH
        </Badge>
      )
    default:
      return <Badge variant="secondary">WARNING</Badge>
  }
}

function GapStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'RESOLVED':
      return (
        <Badge variant="success" className="gap-1">
          <CheckCircle2 className="h-3 w-3" /> RESOLVED
        </Badge>
      )
    case 'DOCUMENTED_EXCEPTION':
      return <Badge variant="outline">DOCUMENTED EXCEPTION</Badge>
    case 'REOPENED':
      return <Badge variant="destructive">REOPENED</Badge>
    default:
      return <Badge variant="warning">OPEN</Badge>
  }
}

function bucketStyle(bucket: CoverageBucket): string {
  switch (bucket.status) {
    case 'COVERED':
      return 'border-emerald-200 bg-emerald-50 text-emerald-950 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-200'
    case 'COVERED_ZERO_CONSUMPTION':
      return 'border-teal-200 bg-teal-50 text-teal-950 dark:border-teal-900 dark:bg-teal-950/30 dark:text-teal-200'
    case 'NOT_APPLICABLE':
      return 'border-border bg-muted/40 text-muted-foreground'
    case 'UNVERIFIED_EVIDENCE':
      return 'border-amber-200 bg-amber-50 text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200'
    default:
      return 'border-red-200 bg-red-50 text-red-950 dark:border-red-900 dark:bg-red-950/30 dark:text-red-200'
  }
}

export function EvidenceReview() {
  const qc = useQueryClient()
  const toast = useToast()
  const {
    isAuthenticated,
    openAuthModal,
    organizations,
    selectedOrgId,
    setSelectedOrgId,
    periods,
    selectedPeriodId,
    setSelectedPeriodId,
    canWrite,
    canAudit,
    globalSearch,
  } = useWorkspace()

  const [severityFilter, setSeverityFilter] = useState<string>('ALL')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const [searchText, setSearchText] = useState<string>('')

  const [selectedGapId, setSelectedGapId] = useState<string | null>(null)
  const [resolutionType, setResolutionType] = useState<string>('FIXED_IN_LEDGER')
  const [resolutionNote, setResolutionNote] = useState<string>('')
  const [reopenReason, setReopenReason] = useState<string>('')

  const [coverageModalOpen, setCoverageModalOpen] = useState<boolean>(false)
  const [covFrequency, setCovFrequency] = useState<string>('monthly')
  const [covNaMonths, setCovNaMonths] = useState<string>('')

  const gapsQuery = usePeriodGaps(selectedPeriodId, severityFilter, statusFilter)
  const gapDetailQuery = useGapDetail(selectedGapId)
  const scanMutation = useScanGapsMutation(selectedPeriodId)

  const summary = gapsQuery.data ?? null

  useEffect(() => {
    if (summary?.coverage.frequency) {
      setCovFrequency(summary.coverage.frequency)
    }
  }, [summary?.coverage.frequency])

  const resolveMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post<EvidenceGapDetail>(`/api/evidence-gaps/${selectedGapId}/resolve`, {
          resolution_type: resolutionType,
          resolution_note: resolutionNote.trim(),
        }),
      ),
    onSuccess: (updated) => {
      toast.success('Gap resolution saved', `Gap marked as ${updated.status}.`)
      setResolutionNote('')
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['gap-detail', selectedGapId] })
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
    },
    onError: (err) => toast.error('Resolution blocked', (err as Error).message),
  })

  const reopenMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post<EvidenceGapDetail>(`/api/evidence-gaps/${selectedGapId}/reopen`, {
          reason: reopenReason.trim(),
        }),
      ),
    onSuccess: () => {
      toast.warning('Gap reopened', 'Audit history recorded and active submissions marked stale.')
      setReopenReason('')
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['gap-detail', selectedGapId] })
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
    },
    onError: (err) => toast.error('Reopen failed', (err as Error).message),
  })

  const saveCoverageMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.patch(`/api/organizations/${selectedOrgId}/reporting-periods/${selectedPeriodId}`, {
          coverage_config: {
            frequency: covFrequency,
            not_applicable_months: covNaMonths
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean),
          },
        }),
      ),
    onSuccess: () => {
      toast.success('Coverage rules updated', 'Run Gap Scan to refresh completeness checks.')
      setCoverageModalOpen(false)
      qc.invalidateQueries({ queryKey: ['gaps', selectedPeriodId] })
      qc.invalidateQueries({ queryKey: ['coverage', selectedPeriodId] })
    },
    onError: (err) => toast.error('Update failed', (err as Error).message),
  })

  const activeQueryText = (searchText || globalSearch).trim().toLowerCase()
  const filteredGaps = (summary?.gaps ?? []).filter((g: EvidenceGap) => {
    if (!activeQueryText) return true
    return (
      g.title.toLowerCase().includes(activeQueryText) ||
      g.issue_type.toLowerCase().includes(activeQueryText) ||
      g.description.toLowerCase().includes(activeQueryText)
    )
  })

  const detailGap = gapDetailQuery.data ?? null

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Evidence Gaps & Completeness</h1>
          <p className="text-sm text-muted-foreground">
            Deterministic completeness verification, documented exception governance, and resolution tracking. Never hides unresolved defects.
          </p>
        </div>
        {isAuthenticated && (
          <div className="flex flex-wrap items-center gap-2">
            {canWrite && (
              <Button variant="outline" size="sm" onClick={() => setCoverageModalOpen(true)} disabled={!selectedPeriodId}>
                <SlidersHorizontal className="mr-1.5 h-3.5 w-3.5" /> Coverage Rules
              </Button>
            )}
            <Button
              size="sm"
              disabled={!selectedPeriodId || scanMutation.isPending}
              onClick={() =>
                scanMutation.mutate(undefined, {
                  onSuccess: (res) =>
                    toast.success(
                      'Gap scan complete',
                      `${res.open_critical_count} critical · ${res.unresolved_high_count} high · ${res.open_warning_count} warnings`,
                    ),
                  onError: (err) => toast.error('Scan failed', (err as Error).message),
                })
              }
            >
              <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${scanMutation.isPending ? 'animate-spin' : ''}`} />
              {scanMutation.isPending ? 'Scanning…' : 'Run Gap Scan'}
            </Button>
          </div>
        )}
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && (
        <>
          {/* Filter controls */}
          <Card className="cl-card-shadow">
            <CardContent className="flex flex-wrap items-end gap-3 pt-5">
              {organizations.length > 0 && (
                <div className="min-w-[180px]">
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">Organization</label>
                  <select
                    value={selectedOrgId}
                    onChange={(e) => setSelectedOrgId(e.target.value)}
                    className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs"
                  >
                    {organizations.map((o) => (
                      <option key={o.id} value={o.id}>{o.name}</option>
                    ))}
                  </select>
                </div>
              )}

              <div className="min-w-[200px]">
                <label className="mb-1 block text-xs font-medium text-muted-foreground">Reporting Period</label>
                <select
                  value={selectedPeriodId}
                  onChange={(e) => setSelectedPeriodId(e.target.value)}
                  className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs"
                >
                  {periods.map((p) => (
                    <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
                  ))}
                </select>
              </div>

              <div className="min-w-[155px]">
                <label className="mb-1 block text-xs font-medium text-muted-foreground">Severity</label>
                <select
                  value={severityFilter}
                  onChange={(e) => setSeverityFilter(e.target.value)}
                  className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs"
                >
                  <option value="ALL">All Severities</option>
                  <option value="CRITICAL">CRITICAL (Blocking)</option>
                  <option value="HIGH">HIGH (Blocking)</option>
                  <option value="WARNING">WARNING</option>
                </select>
              </div>

              <div className="min-w-[165px]">
                <label className="mb-1 block text-xs font-medium text-muted-foreground">Status</label>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="w-full rounded-md border bg-background px-2.5 py-1.5 text-xs"
                >
                  <option value="ALL">All Statuses</option>
                  <option value="OPEN">OPEN</option>
                  <option value="REOPENED">REOPENED</option>
                  <option value="DOCUMENTED_EXCEPTION">DOCUMENTED EXCEPTION</option>
                  <option value="RESOLVED">RESOLVED</option>
                </select>
              </div>

              <div className="relative flex-1 min-w-[200px]">
                <Search className="pointer-events-none absolute left-2.5 top-7 h-3.5 w-3.5 text-muted-foreground" />
                <label className="mb-1 block text-xs font-medium text-muted-foreground">Filter Issues</label>
                <input
                  value={searchText}
                  onChange={(e) => setSearchText(e.target.value)}
                  placeholder="Search issue type, title, or detail…"
                  className="w-full rounded-md border bg-background pl-8 pr-3 py-1.5 text-xs"
                />
              </div>
            </CardContent>
          </Card>

          {summary && (
            <>
              {/* KPI cards */}
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Open Critical</CardDescription>
                    <CardTitle className="text-2xl text-red-600">{summary.open_critical_count}</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">Cannot waive; must fix</CardContent>
                </Card>
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Unresolved High</CardDescription>
                    <CardTitle className="text-2xl text-amber-600">{summary.unresolved_high_count}</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">Fix or documented exception</CardContent>
                </Card>
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Warnings</CardDescription>
                    <CardTitle className="text-2xl">{summary.open_warning_count}</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">Non-blocking audit flags</CardContent>
                </Card>
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Resolved / Exceptions</CardDescription>
                    <CardTitle className="text-2xl text-emerald-700 dark:text-emerald-400">
                      {summary.resolved_count + summary.documented_exception_count}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    {summary.resolved_count} fixed · {summary.documented_exception_count} waived
                  </CardContent>
                </Card>
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-1.5">
                    <CardDescription>Period Coverage ({summary.coverage.frequency})</CardDescription>
                    <CardTitle className="text-2xl">{summary.coverage.coverage_pct}%</CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-muted-foreground">
                    {summary.coverage.covered_buckets}/{summary.coverage.applicable_buckets} covered
                    {summary.coverage.zero_consumption_buckets > 0 && ` (${summary.coverage.zero_consumption_buckets} zero)`}
                  </CardContent>
                </Card>
              </div>

              {/* Coverage grid */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-2">
                  <CardTitle className="text-base">Reporting Period Coverage Timeline</CardTitle>
                  <CardDescription>
                    Verified evidence, verified zero-consumption, unverified uploads, not-applicable months, and missing intervals.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <div className="grid gap-2.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6">
                    {summary.coverage.buckets.map((b) => (
                      <div key={b.label} className={`rounded-lg border p-3 text-xs ${bucketStyle(b)}`}>
                        <div className="font-semibold">{b.label}</div>
                        <div className="mt-1 font-medium">{b.status.replace(/_/g, ' ')}</div>
                        <div className="mt-1 opacity-80 line-clamp-2" title={b.note}>{b.note}</div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            </>
          )}

          {/* Gaps Table */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <ShieldAlert className="h-4 w-4 text-primary" /> Detected Evidence Gaps ({filteredGaps.length})
                </CardTitle>
                <CardDescription>
                  {summary?.can_approve
                    ? 'Blocking gates cleared — eligible for auditor submission.'
                    : 'Resolve CRITICAL gaps and resolve or document HIGH gaps prior to approval.'}
                </CardDescription>
              </div>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" asChild>
                  <Link to="/evidence"><Upload className="mr-1.5 h-3.5 w-3.5" /> Upload Evidence</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link to="/ledger"><BookOpen className="mr-1.5 h-3.5 w-3.5" /> Fix in Ledger</Link>
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {gapsQuery.isError ? (
                <ErrorState message={(gapsQuery.error as Error).message} onRetry={() => gapsQuery.refetch()} />
              ) : gapsQuery.isLoading ? (
                <TableSkeleton rows={5} />
              ) : filteredGaps.length === 0 ? (
                <EmptyState
                  icon={<CheckCircle2 className="h-9 w-9 text-emerald-600" />}
                  title="No matching evidence gaps"
                  description="Run Gap Scan to refresh checks against the latest evidence, ledger records, and calculation results."
                />
              ) : (
                <ResponsiveTable>
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b bg-muted/30 text-xs uppercase text-muted-foreground">
                        <th className="py-2.5 px-3">Severity</th>
                        <th className="py-2.5 px-3">Issue Type</th>
                        <th className="py-2.5 px-3">Summary & Action</th>
                        <th className="py-2.5 px-3">Status</th>
                        <th className="py-2.5 px-3 text-right">Details</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {filteredGaps.map((gap) => (
                        <tr key={gap.id} className="hover:bg-muted/20">
                          <td className="py-3 px-3 align-top whitespace-nowrap">
                            <SeverityBadge severity={gap.severity} />
                          </td>
                          <td className="py-3 px-3 align-top font-mono text-xs whitespace-nowrap">
                            {gap.issue_type}
                          </td>
                          <td className="py-3 px-3 align-top">
                            <div className="font-medium">{gap.title}</div>
                            <div className="text-xs text-muted-foreground mt-0.5">{gap.description}</div>
                            <div className="text-xs text-primary mt-1">Action: {gap.recommended_action}</div>
                          </td>
                          <td className="py-3 px-3 align-top whitespace-nowrap">
                            <GapStatusBadge status={gap.status} />
                          </td>
                          <td className="py-3 px-3 align-top text-right whitespace-nowrap">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => {
                                setSelectedGapId(gap.id)
                                setResolutionType('FIXED_IN_LEDGER')
                                setResolutionNote('')
                                setReopenReason('')
                              }}
                            >
                              <FileWarning className="mr-1.5 h-3.5 w-3.5" /> Inspect / Resolve
                            </Button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ResponsiveTable>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {/* Gap Detail & Resolution Dialog */}
      <Dialog
        open={Boolean(selectedGapId)}
        onClose={() => setSelectedGapId(null)}
        title={detailGap?.title || 'Loading gap details…'}
        description={detailGap ? `${detailGap.issue_type} · ${detailGap.severity}` : undefined}
        maxWidthClass="max-w-2xl"
      >
        {detailGap && (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <SeverityBadge severity={detailGap.severity} />
              <GapStatusBadge status={detailGap.status} />
            </div>

            <div className="rounded-lg bg-muted/40 p-3.5 space-y-2 text-sm">
              <p>{detailGap.description}</p>
              <p className="text-xs font-medium text-primary">Recommended: {detailGap.recommended_action}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                <Button variant="outline" size="sm" asChild>
                  <Link to="/evidence">Upload Missing Evidence</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link to="/ledger">Open Source Ledger</Link>
                </Button>
              </div>
            </div>

            {detailGap.status !== 'RESOLVED' && canWrite && (
              <div className="rounded-lg border p-4 space-y-3">
                <div className="text-sm font-semibold">Record Resolution</div>
                <div>
                  <label htmlFor="gap-res-type" className="mb-1 block text-xs font-medium text-muted-foreground">
                    Resolution Type
                  </label>
                  <select
                    id="gap-res-type"
                    value={resolutionType}
                    onChange={(e) => setResolutionType(e.target.value)}
                    className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                  >
                    <option value="FIXED_IN_LEDGER">Fixed in Source Ledger / Calculations</option>
                    <option value="EVIDENCE_UPLOADED">Supporting Evidence Uploaded</option>
                    <option value="NOT_APPLICABLE">Confirmed Not Applicable</option>
                    <option value="FALSE_POSITIVE">Verified False Positive</option>
                    <option value="DOCUMENTED_EXCEPTION" disabled={detailGap.severity === 'CRITICAL'}>
                      Documented Exception {detailGap.severity === 'CRITICAL' ? '(Blocked for CRITICAL)' : '(HIGH / WARNING)'}
                    </option>
                  </select>
                </div>
                <div>
                  <label htmlFor="gap-res-note" className="mb-1 block text-xs font-medium text-muted-foreground">
                    Audit Justification (Required)
                  </label>
                  <textarea
                    id="gap-res-note"
                    rows={3}
                    value={resolutionNote}
                    onChange={(e) => setResolutionNote(e.target.value)}
                    placeholder="Document corrective evidence or exception justification…"
                    className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                  />
                </div>
                <div className="flex justify-end">
                  <Button
                    size="sm"
                    disabled={resolveMutation.isPending || resolutionNote.trim().length < 3}
                    onClick={() => resolveMutation.mutate()}
                  >
                    {resolveMutation.isPending ? 'Saving…' : 'Submit Resolution'}
                  </Button>
                </div>
              </div>
            )}

            {(detailGap.status === 'RESOLVED' || detailGap.status === 'DOCUMENTED_EXCEPTION') &&
              (canWrite || canAudit) && (
                <div className="rounded-lg border p-4 space-y-3">
                  <div className="text-sm font-semibold">Reopen Issue</div>
                  <textarea
                    rows={2}
                    value={reopenReason}
                    onChange={(e) => setReopenReason(e.target.value)}
                    placeholder="Provide mandatory audit reason for reopening…"
                    className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                  />
                  <div className="flex justify-end">
                    <Button
                      variant="destructive"
                      size="sm"
                      disabled={reopenMutation.isPending || reopenReason.trim().length < 3}
                      onClick={() => reopenMutation.mutate()}
                    >
                      <RotateCcw className="mr-1.5 h-3.5 w-3.5" /> Reopen Gap
                    </Button>
                  </div>
                </div>
              )}

            <div className="space-y-2">
              <div className="text-sm font-semibold">Resolution Audit History</div>
              {detailGap.resolutions.length === 0 ? (
                <p className="text-muted-foreground">No resolution history recorded yet.</p>
              ) : (
                <div className="space-y-2">
                  {detailGap.resolutions.map((r) => (
                    <div key={r.id} className="rounded-md border p-3">
                      <div className="flex items-center justify-between font-medium">
                        <span>{r.action}: {r.previous_status} → {r.new_status}</span>
                        <span className="text-muted-foreground">{new Date(r.created_at).toLocaleString()}</span>
                      </div>
                      <p className="mt-1 text-muted-foreground">{r.resolution_note}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Dialog>

      {/* Coverage Rules Dialog */}
      <Dialog
        open={coverageModalOpen}
        onClose={() => setCoverageModalOpen(false)}
        title="Configure Coverage Schedule"
        description="Set expected evidence cadence and any explicitly shut-down / not-applicable months."
        maxWidthClass="max-w-md"
      >
        <div className="space-y-3">
          <div>
            <label htmlFor="cov-freq" className="mb-1 block text-xs font-medium text-muted-foreground">
              Reporting Frequency
            </label>
            <select
              id="cov-freq"
              value={covFrequency}
              onChange={(e) => setCovFrequency(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="monthly">Monthly</option>
              <option value="quarterly">Quarterly</option>
              <option value="annual">Annual</option>
            </select>
          </div>
          <div>
            <label htmlFor="cov-na" className="mb-1 block text-xs font-medium text-muted-foreground">
              Not-Applicable Intervals (comma-separated, e.g. 2026-07, 2026-08)
            </label>
            <input
              id="cov-na"
              value={covNaMonths}
              onChange={(e) => setCovNaMonths(e.target.value)}
              placeholder="2026-07, 2026-08"
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={() => setCoverageModalOpen(false)}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => saveCoverageMutation.mutate()} disabled={saveCoverageMutation.isPending}>
              Save Coverage Rules
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  )
}
