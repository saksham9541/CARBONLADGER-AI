import { useCallback, useEffect, useState } from 'react'
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  FileWarning,
  KeyRound,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  X,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { OrganizationItem } from '@/types/ledger'
import type { ReportingPeriodItem } from '@/types/factorsAndCalculations'
import type {
  CoverageBucket,
  EvidenceGap,
  EvidenceGapDetail,
  GapSummaryResponse,
} from '@/types/workflow'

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
      return 'border-green-200 bg-green-50 text-green-900'
    case 'COVERED_ZERO_CONSUMPTION':
      return 'border-teal-200 bg-teal-50 text-teal-900'
    case 'NOT_APPLICABLE':
      return 'border-border bg-muted/40 text-muted-foreground'
    case 'UNVERIFIED_EVIDENCE':
      return 'border-amber-200 bg-amber-50 text-amber-900'
    default:
      return 'border-red-200 bg-red-50 text-red-900'
  }
}

export function EvidenceReview() {
  const [tokenInput, setTokenInput] = useState<string>(getAuthToken() || '')
  const [authRequired, setAuthRequired] = useState<boolean>(false)
  const [organizations, setOrganizations] = useState<OrganizationItem[]>([])
  const [selectedOrgId, setSelectedOrgId] = useState<string>('')
  const [periods, setPeriods] = useState<ReportingPeriodItem[]>([])
  const [selectedPeriodId, setSelectedPeriodId] = useState<string>('')

  const [summary, setSummary] = useState<GapSummaryResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [scanning, setScanning] = useState<boolean>(false)
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  // Filters
  const [severityFilter, setSeverityFilter] = useState<string>('ALL')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const [searchText, setSearchText] = useState<string>('')

  // Detail & resolution modal
  const [selectedGap, setSelectedGap] = useState<EvidenceGapDetail | null>(null)
  const [resolutionType, setResolutionType] = useState<string>('FIXED_IN_LEDGER')
  const [resolutionNote, setResolutionNote] = useState<string>('')
  const [reopenReason, setReopenReason] = useState<string>('')
  const [submittingAction, setSubmittingAction] = useState<boolean>(false)

  // Coverage config modal
  const [coverageModalOpen, setCoverageModalOpen] = useState<boolean>(false)
  const [covFrequency, setCovFrequency] = useState<string>('monthly')
  const [covNaMonths, setCovNaMonths] = useState<string>('')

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
      if (!selectedOrgId) {
        setSelectedOrgId(res.data[0].id)
      }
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

  const loadGaps = useCallback(async () => {
    if (!selectedPeriodId) return
    setLoading(true)
    const params = new URLSearchParams()
    if (severityFilter !== 'ALL') params.set('severity', severityFilter)
    if (statusFilter !== 'ALL') params.set('status', statusFilter)
    const qs = params.toString() ? `?${params.toString()}` : ''
    const res = await api.get<GapSummaryResponse>(`/reporting-periods/${selectedPeriodId}/gaps${qs}`)
    if (res.status === 401) {
      setAuthRequired(true)
    } else if (res.data) {
      setSummary(res.data)
      setCovFrequency(res.data.coverage.frequency || 'monthly')
    } else if (res.error) {
      setBanner({ type: 'error', text: res.error })
    }
    setLoading(false)
  }, [selectedPeriodId, severityFilter, statusFilter])

  useEffect(() => {
    loadOrganizations()
  }, [loadOrganizations])

  useEffect(() => {
    if (selectedOrgId) loadPeriods(selectedOrgId)
  }, [selectedOrgId, loadPeriods])

  useEffect(() => {
    if (selectedPeriodId) loadGaps()
  }, [selectedPeriodId, loadGaps])

  const handleSaveToken = () => {
    setAuthToken(tokenInput)
    setAuthRequired(false)
    loadOrganizations()
  }

  const handleScanGaps = async () => {
    if (!selectedPeriodId) return
    setScanning(true)
    setBanner(null)
    const res = await api.post<GapSummaryResponse>(`/reporting-periods/${selectedPeriodId}/gaps/scan`, {})
    setScanning(false)
    if (res.data) {
      setSummary(res.data)
      setBanner({
        type: 'success',
        text: `Gap scan completed: ${res.data.open_critical_count} critical, ${res.data.unresolved_high_count} high, ${res.data.open_warning_count} warnings.`,
      })
    } else {
      setBanner({ type: 'error', text: res.error || 'Failed to scan reporting period gaps' })
    }
  }

  const openGapDetail = async (gap: EvidenceGap) => {
    const res = await api.get<EvidenceGapDetail>(`/evidence-gaps/${gap.id}`)
    if (res.data) {
      setSelectedGap(res.data)
      setResolutionType('FIXED_IN_LEDGER')
      setResolutionNote('')
      setReopenReason('')
    } else {
      setBanner({ type: 'error', text: res.error || 'Failed to load gap detail' })
    }
  }

  const handleResolveGap = async () => {
    if (!selectedGap || !resolutionNote.trim()) return
    setSubmittingAction(true)
    const res = await api.post<EvidenceGapDetail>(`/evidence-gaps/${selectedGap.id}/resolve`, {
      resolution_type: resolutionType,
      resolution_note: resolutionNote.trim(),
    })
    setSubmittingAction(false)
    if (res.data) {
      setSelectedGap(res.data)
      setResolutionNote('')
      setBanner({ type: 'success', text: `Gap updated to ${res.data.status}.` })
      loadGaps()
    } else {
      setBanner({ type: 'error', text: res.error || 'Failed to resolve gap' })
    }
  }

  const handleReopenGap = async () => {
    if (!selectedGap || !reopenReason.trim()) return
    setSubmittingAction(true)
    const res = await api.post<EvidenceGapDetail>(`/evidence-gaps/${selectedGap.id}/reopen`, {
      reason: reopenReason.trim(),
    })
    setSubmittingAction(false)
    if (res.data) {
      setSelectedGap(res.data)
      setReopenReason('')
      setBanner({ type: 'success', text: 'Gap reopened and audit history recorded.' })
      loadGaps()
    } else {
      setBanner({ type: 'error', text: res.error || 'Failed to reopen gap' })
    }
  }

  const handleSaveCoverageConfig = async () => {
    if (!selectedOrgId || !selectedPeriodId) return
    const naList = covNaMonths
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    const res = await api.patch(`/organizations/${selectedOrgId}/reporting-periods/${selectedPeriodId}`, {
      coverage_config: {
        frequency: covFrequency,
        not_applicable_months: naList,
      },
    })
    if (res.error) {
      setBanner({ type: 'error', text: res.error })
    } else {
      setCoverageModalOpen(false)
      setBanner({ type: 'success', text: 'Coverage settings updated. Run Gap Scan to refresh checks.' })
      loadGaps()
    }
  }

  const filteredGaps = (summary?.gaps || []).filter((g) => {
    if (!searchText.trim()) return true
    const q = searchText.toLowerCase()
    return (
      g.title.toLowerCase().includes(q) ||
      g.issue_type.toLowerCase().includes(q) ||
      g.description.toLowerCase().includes(q)
    )
  })

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Evidence Gap & Exception Review</h1>
          <p className="text-sm text-muted-foreground">
            Deterministic completeness verification, provenance audit, and gap resolution tracking prior to sign-off.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => setCoverageModalOpen(true)} disabled={!selectedPeriodId}>
            <SlidersHorizontal className="mr-1.5 h-4 w-4" />
            Coverage Rules
          </Button>
          <Button size="sm" onClick={handleScanGaps} disabled={scanning || !selectedPeriodId}>
            <RefreshCw className={`mr-1.5 h-4 w-4 ${scanning ? 'animate-spin' : ''}`} />
            {scanning ? 'Scanning…' : 'Run Gap Scan'}
          </Button>
        </div>
      </div>

      {/* Auth prompt if 401 */}
      {authRequired && (
        <Card className="border-amber-300 bg-amber-50/70">
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <KeyRound className="h-4 w-4" /> Authentication Token Required
            </CardTitle>
            <CardDescription>
              Paste a valid Supabase/API Bearer JWT to inspect organization evidence gaps.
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

      {/* Status banner */}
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
          <div className="min-w-[220px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Organization</label>
            <select
              value={selectedOrgId}
              onChange={(e) => {
                setSelectedOrgId(e.target.value)
                setSelectedPeriodId('')
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>{org.name}</option>
              ))}
            </select>
          </div>

          <div className="min-w-[240px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Reporting Period</label>
            <select
              value={selectedPeriodId}
              onChange={(e) => setSelectedPeriodId(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {periods.map((p) => (
                <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
              ))}
            </select>
          </div>

          <div className="min-w-[160px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Severity</label>
            <select
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="ALL">All Severities</option>
              <option value="CRITICAL">CRITICAL (Blocking)</option>
              <option value="HIGH">HIGH (Blocking unless Exception)</option>
              <option value="WARNING">WARNING</option>
            </select>
          </div>

          <div className="min-w-[170px]">
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Status</label>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="ALL">All Statuses</option>
              <option value="OPEN">OPEN</option>
              <option value="REOPENED">REOPENED</option>
              <option value="DOCUMENTED_EXCEPTION">DOCUMENTED EXCEPTION</option>
              <option value="RESOLVED">RESOLVED</option>
            </select>
          </div>

          <div className="relative flex-1 min-w-[200px]">
            <Search className="absolute left-3 top-8 h-4 w-4 text-muted-foreground" />
            <label className="mb-1 block text-xs font-medium text-muted-foreground">Search Issues</label>
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Filter by issue type, title, or detail…"
              className="w-full rounded-md border bg-background pl-9 pr-3 py-2 text-sm"
            />
          </div>
        </CardContent>
      </Card>

      {/* KPI Summary Cards */}
      {summary && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Open Critical</CardDescription>
              <CardTitle className="text-2xl text-red-600">{summary.open_critical_count}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Must be fixed (cannot waive)
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Unresolved High</CardDescription>
              <CardTitle className="text-2xl text-amber-600">{summary.unresolved_high_count}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Resolve or document exception
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Warnings</CardDescription>
              <CardTitle className="text-2xl">{summary.open_warning_count}</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              Advisory audit notes
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Resolved / Exceptions</CardDescription>
              <CardTitle className="text-2xl text-green-700">
                {summary.resolved_count + summary.documented_exception_count}
              </CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {summary.resolved_count} fixed • {summary.documented_exception_count} waived
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription>Period Coverage ({summary.coverage.frequency})</CardDescription>
              <CardTitle className="text-2xl">{summary.coverage.coverage_pct}%</CardTitle>
            </CardHeader>
            <CardContent className="text-xs text-muted-foreground">
              {summary.coverage.covered_buckets}/{summary.coverage.applicable_buckets} covered
              {summary.coverage.zero_consumption_buckets > 0 && ` (${summary.coverage.zero_consumption_buckets} zero)`}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Period Coverage Visual Matrix */}
      {summary && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">Reporting Period Completeness Coverage</CardTitle>
            <CardDescription>
              Distinguishes verified evidence, verified zero-consumption records, unverified uploads, not-applicable intervals, and missing periods.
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
      )}

      {/* Issues Table */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldAlert className="h-4 w-4 text-primary" /> Detected Evidence & Calculation Gaps
              </CardTitle>
              <CardDescription>
                {summary
                  ? summary.can_approve
                    ? 'All blocking gates cleared — worksheet is eligible for approval submission.'
                    : 'Approval blocked until CRITICAL gaps are resolved and HIGH gaps are resolved or documented.'
                  : 'Select a reporting period and run a gap scan.'}
              </CardDescription>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="py-10 text-center text-sm text-muted-foreground">Loading evidence gaps…</div>
          ) : filteredGaps.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-lg border border-dashed py-12 text-center">
              <CheckCircle2 className="h-10 w-10 text-green-600/80 mb-2" />
              <div className="font-medium">No matching gaps found</div>
              <div className="text-xs text-muted-foreground mt-1">
                Run Gap Scan to refresh checks against the latest evidence, ledger, and calculations.
              </div>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b text-xs uppercase text-muted-foreground">
                    <th className="py-2.5 pr-3">Severity</th>
                    <th className="py-2.5 pr-3">Issue Type</th>
                    <th className="py-2.5 pr-3">Summary & Recommendation</th>
                    <th className="py-2.5 pr-3">Status</th>
                    <th className="py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {filteredGaps.map((gap) => (
                    <tr key={gap.id} className="hover:bg-muted/30">
                      <td className="py-3 pr-3 align-top whitespace-nowrap">
                        <SeverityBadge severity={gap.severity} />
                      </td>
                      <td className="py-3 pr-3 align-top font-mono text-xs whitespace-nowrap">
                        {gap.issue_type}
                      </td>
                      <td className="py-3 pr-3 align-top">
                        <div className="font-medium">{gap.title}</div>
                        <div className="text-xs text-muted-foreground mt-0.5">{gap.description}</div>
                        <div className="text-xs text-primary/90 mt-1">
                          Action: {gap.recommended_action}
                        </div>
                      </td>
                      <td className="py-3 pr-3 align-top whitespace-nowrap">
                        <GapStatusBadge status={gap.status} />
                      </td>
                      <td className="py-3 align-top text-right whitespace-nowrap">
                        <Button variant="outline" size="sm" onClick={() => openGapDetail(gap)}>
                          <FileWarning className="mr-1.5 h-3.5 w-3.5" />
                          Inspect / Resolve
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Gap Detail & Resolution Modal */}
      {selectedGap && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border bg-background p-6 shadow-xl space-y-5">
            <div className="flex items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <SeverityBadge severity={selectedGap.severity} />
                  <GapStatusBadge status={selectedGap.status} />
                  <span className="font-mono text-xs text-muted-foreground">{selectedGap.issue_type}</span>
                </div>
                <h2 className="mt-2 text-lg font-bold">{selectedGap.title}</h2>
              </div>
              <button onClick={() => setSelectedGap(null)} className="rounded p-1 hover:bg-muted">
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="rounded-lg bg-muted/50 p-3.5 text-sm space-y-2">
              <p>{selectedGap.description}</p>
              <p className="text-xs text-primary font-medium">Recommended: {selectedGap.recommended_action}</p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 text-xs text-muted-foreground font-mono">
                {selectedGap.affected_activity_id && <div>Activity: {selectedGap.affected_activity_id.slice(0, 8)}…</div>}
                {selectedGap.affected_evidence_id && <div>Evidence: {selectedGap.affected_evidence_id.slice(0, 8)}…</div>}
                {selectedGap.affected_calculation_id && <div>Calc: {selectedGap.affected_calculation_id.slice(0, 8)}…</div>}
              </div>
            </div>

            {/* Resolve form if OPEN or REOPENED or DOCUMENTED_EXCEPTION */}
            {selectedGap.status !== 'RESOLVED' ? (
              <div className="space-y-3 rounded-lg border p-4">
                <div className="text-sm font-semibold">Record Gap Resolution</div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">Resolution Type</label>
                  <select
                    value={resolutionType}
                    onChange={(e) => setResolutionType(e.target.value)}
                    className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                  >
                    <option value="FIXED_IN_LEDGER">Fixed in Source Ledger / Calculations</option>
                    <option value="EVIDENCE_UPLOADED">Supporting Evidence Uploaded</option>
                    <option value="NOT_APPLICABLE">Confirmed Not Applicable</option>
                    <option value="FALSE_POSITIVE">Verified False Positive</option>
                    <option
                      value="DOCUMENTED_EXCEPTION"
                      disabled={selectedGap.severity === 'CRITICAL'}
                    >
                      Documented Exception {selectedGap.severity === 'CRITICAL' ? '(Blocked for CRITICAL)' : '(HIGH / WARNING)'}
                    </option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-muted-foreground">
                    Audit Justification / Resolution Note (Required)
                  </label>
                  <textarea
                    rows={3}
                    value={resolutionNote}
                    onChange={(e) => setResolutionNote(e.target.value)}
                    placeholder="Document exact corrective actions, evidence references, or exception rationale…"
                    className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <Button
                    size="sm"
                    disabled={submittingAction || resolutionNote.trim().length < 3}
                    onClick={handleResolveGap}
                  >
                    {submittingAction ? 'Saving…' : 'Submit Resolution'}
                  </Button>
                </div>
              </div>
            ) : (
              <div className="space-y-3 rounded-lg border p-4">
                <div className="text-sm font-semibold">Reopen Resolved Gap</div>
                <textarea
                  rows={2}
                  value={reopenReason}
                  onChange={(e) => setReopenReason(e.target.value)}
                  placeholder="Enter reason to reopen this gap for further investigation…"
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                />
                <div className="flex justify-end">
                  <Button
                    variant="destructive"
                    size="sm"
                    disabled={submittingAction || reopenReason.trim().length < 3}
                    onClick={handleReopenGap}
                  >
                    <RotateCcw className="mr-1.5 h-3.5 w-3.5" /> Reopen Gap
                  </Button>
                </div>
              </div>
            )}

            {/* Resolution History */}
            <div className="space-y-2">
              <div className="text-sm font-semibold">Resolution Audit History</div>
              {selectedGap.resolutions.length === 0 ? (
                <div className="text-xs text-muted-foreground">No resolution actions recorded yet.</div>
              ) : (
                <div className="space-y-2">
                  {selectedGap.resolutions.map((r) => (
                    <div key={r.id} className="rounded-md border p-3 text-xs">
                      <div className="flex items-center justify-between font-medium">
                        <span>{r.action}: {r.previous_status} → {r.new_status}</span>
                        <span className="text-muted-foreground">
                          {new Date(r.created_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="mt-1 text-muted-foreground">{r.resolution_note}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Coverage Settings Modal */}
      {coverageModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="w-full max-w-md rounded-xl border bg-background p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-bold">Configure Coverage Schedule</h2>
              <button onClick={() => setCoverageModalOpen(false)} className="rounded p-1 hover:bg-muted">
                <X className="h-5 w-5" />
              </button>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-muted-foreground">Reporting Frequency</label>
              <select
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
              <label className="mb-1 block text-xs font-medium text-muted-foreground">
                Not-Applicable Intervals (comma-separated, e.g. 2026-07, 2026-08)
              </label>
              <input
                value={covNaMonths}
                onChange={(e) => setCovNaMonths(e.target.value)}
                placeholder="2026-07, 2026-08"
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              />
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" size="sm" onClick={() => setCoverageModalOpen(false)}>Cancel</Button>
              <Button size="sm" onClick={handleSaveCoverageConfig}>Save Coverage Rules</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
