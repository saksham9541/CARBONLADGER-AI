import { useMemo } from 'react'
import {
  Activity,
  AlertOctagon,
  ArrowRight,
  BookOpen,
  Calculator,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  FlaskConical,
  History,
  Leaf,
  Shield,
  ShieldCheck,
  Upload,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import {
  useCalculationRunResults,
  useCalculationRuns,
  useEvidenceFiles,
  useLedgerQuery,
  usePeriodGaps,
  useWorksheetApprovalHistory,
  useWorksheetApprovalStatus,
} from '@/hooks/useCarbonQueries'
import { useHealthCheck } from '@/hooks/useHealthCheck'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { AuthRequiredBanner, EmptyState } from '@/components/ui/empty-state'
import { KpiGridSkeleton } from '@/components/ui/skeleton'

const SCOPE_COLORS = ['#059669', '#0284c7', '#d97706']

function formatTons(raw: string | number | null | undefined, precision = 2): string {
  if (raw === null || raw === undefined || raw === '') return '0.00'
  const n = Number(raw)
  if (Number.isNaN(n)) return '0.00'
  return n.toFixed(precision)
}

export function Dashboard() {
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrgId,
    selectedOrganization,
    selectedPeriodId,
    selectedPeriod,
    periods,
    preferences,
    canWrite,
  } = useWorkspace()

  const { health, loading: healthLoading, error: healthError } = useHealthCheck()

  const runsQuery = useCalculationRuns(selectedOrgId, selectedPeriodId)
  const latestRun = runsQuery.data?.items?.[0] ?? null
  const resultsQuery = useCalculationRunResults(latestRun?.id ?? null)
  const approvalQuery = useWorksheetApprovalStatus(selectedPeriodId)
  const historyQuery = useWorksheetApprovalHistory(selectedPeriodId)
  const gapsQuery = usePeriodGaps(selectedPeriodId)
  const evidenceQuery = useEvidenceFiles(selectedOrgId, selectedPeriodId)
  const ledgerQuery = useLedgerQuery({ orgId: selectedOrgId, periodId: selectedPeriodId, size: 100 })
  const orgAllRunsQuery = useCalculationRuns(selectedOrgId)

  const ws = approvalQuery.data?.worksheet
  const precision = preferences.decimalPrecision

  const totalT = ws?.total_emissions_t_co2e ?? latestRun?.total_emissions_t_co2e ?? '0'
  const scope1T = ws?.scope1_t_co2e ?? '0'
  const scope2T = ws?.scope2_t_co2e ?? '0'
  const scope3T = ws?.scope3_t_co2e ?? '0'

  const coveragePct = gapsQuery.data?.coverage.coverage_pct ?? approvalQuery.data?.coverage.coverage_pct
  const openCritical = gapsQuery.data?.open_critical_count ?? 0
  const unresolvedHigh = gapsQuery.data?.unresolved_high_count ?? 0
  const openGapsTotal = openCritical + unresolvedHigh + (gapsQuery.data?.open_warning_count ?? 0)
  const pendingApprovalFlag =
    ws && ['SUBMITTED', 'UNDER_REVIEW'].includes(ws.workflow_status) ? 1 : 0

  // Map activity record dates/types ONLY to display backend-calculated emissions_t_co2e
  const ledgerMap = useMemo(() => {
    const map = new Map<string, { activityType: string; month: string }>()
    for (const item of ledgerQuery.data?.items ?? []) {
      const month = item.date_start ? item.date_start.slice(0, 7) : 'Undated'
      map.set(item.id, { activityType: item.activity_type || item.evidence_type, month })
    }
    return map
  }, [ledgerQuery.data])

  const scopeChartData = useMemo(() => {
    return [
      { name: 'Scope 1', value: Number(scope1T || 0) },
      { name: 'Scope 2', value: Number(scope2T || 0) },
      { name: 'Scope 3', value: Number(scope3T || 0) },
    ].filter((s) => s.value > 0)
  }, [scope1T, scope2T, scope3T])

  const { monthlyData, activityBreakdownData } = useMemo(() => {
    const monthTotals = new Map<string, number>()
    const actTotals = new Map<string, number>()

    for (const res of resultsQuery.data?.items ?? []) {
      const val = Number(res.emissions_t_co2e || 0)
      if (!val) continue
      const meta = ledgerMap.get(res.activity_record_id)
      const month = meta?.month || 'Period'
      const act = meta?.activityType || res.factor_name || 'Activity'
      monthTotals.set(month, (monthTotals.get(month) || 0) + val)
      actTotals.set(act, (actTotals.get(act) || 0) + val)
    }

    const monthly = Array.from(monthTotals.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([month, tco2e]) => ({ month, tco2e: Number(tco2e.toFixed(4)) }))

    const activity = Array.from(actTotals.entries())
      .map(([name, tco2e]) => ({ name, tco2e: Number(tco2e.toFixed(4)) }))
      .sort((a, b) => b.tco2e - a.tco2e)

    return { monthlyData: monthly, activityBreakdownData: activity }
  }, [resultsQuery.data, ledgerMap])

  const periodComparisonData = useMemo(() => {
    const runs = orgAllRunsQuery.data?.items ?? []
    if (periods.length < 2 || runs.length === 0) return []
    return periods
      .map((p) => {
        const match = runs.find((r) => r.reporting_period_id === p.id)
        return match
          ? { name: p.name, tco2e: Number(Number(match.total_emissions_t_co2e || 0).toFixed(4)) }
          : null
      })
      .filter((x): x is { name: string; tco2e: number } => x !== null)
  }, [periods, orgAllRunsQuery.data])

  const isLoadingOverview =
    isAuthenticated &&
    Boolean(selectedPeriodId) &&
    (runsQuery.isLoading || approvalQuery.isLoading || gapsQuery.isLoading)

  const hasAnyInventoryData =
    (evidenceQuery.data?.total ?? 0) > 0 ||
    (ledgerQuery.data?.total ?? 0) > 0 ||
    (runsQuery.data?.items.length ?? 0) > 0

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Overview Dashboard</h1>
          <p className="text-sm text-muted-foreground">
            {selectedOrganization
              ? `${selectedOrganization.name} · ${selectedPeriod ? selectedPeriod.name : 'Select a reporting period'}`
              : 'Auditable greenhouse gas evidence, deterministic engine status, and assurance posture.'}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Badge
            variant={
              healthError
                ? 'destructive'
                : healthLoading
                  ? 'secondary'
                  : health?.status === 'ok'
                    ? 'success'
                    : 'warning'
            }
            className="gap-1.5 px-2.5 py-1"
          >
            <Shield className="h-3 w-3" />
            {healthLoading ? 'Checking API…' : healthError ? 'API Offline' : `API ${health?.status || 'ok'}`}
          </Badge>
          {canWrite && (
            <Button size="sm" asChild>
              <Link to="/evidence">
                <Upload className="mr-1.5 h-3.5 w-3.5" /> Upload Evidence
              </Link>
            </Button>
          )}
        </div>
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && isLoadingOverview && <KpiGridSkeleton count={4} />}

      {isAuthenticated && !isLoadingOverview && (
        <>
          {/* Empty onboarding state for fresh orgs */}
          {!hasAnyInventoryData && (
            <EmptyState
              icon={<Leaf className="h-10 w-10 text-primary" />}
              title="Welcome to CarbonLedger AI"
              description={
                periods.length === 0
                  ? 'Create your first reporting period in Settings, upload electricity bills or fuel invoices, approve an emission factor set, and run the deterministic engine.'
                  : `No evidence or calculation runs recorded yet for ${selectedPeriod?.name || 'this period'}. Start by uploading source documents or emission factor tables.`
              }
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  <Button size="sm" asChild>
                    <Link to="/evidence">
                      <Upload className="mr-1.5 h-3.5 w-3.5" /> Upload Source Evidence
                    </Link>
                  </Button>
                  <Button variant="outline" size="sm" asChild>
                    <Link to="/factors">
                      <FlaskConical className="mr-1.5 h-3.5 w-3.5" /> Manage Emission Factors
                    </Link>
                  </Button>
                </div>
              }
            />
          )}

          {/* KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
            <Card className="cl-card-shadow xl:col-span-2">
              <CardHeader className="pb-1.5">
                <CardDescription>Total Inventory Emissions</CardDescription>
                <CardTitle className="text-2xl font-bold text-primary">
                  {formatTons(totalT, precision)}{' '}
                  <span className="text-xs font-normal text-muted-foreground">tCO2e</span>
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {latestRun ? `Run ${latestRun.status} · ${latestRun.matched_count} matched` : 'No calculation run yet'}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 1</CardDescription>
                <CardTitle className="text-xl">{formatTons(scope1T, 2)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Direct fuel & fleet</CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 2</CardDescription>
                <CardTitle className="text-xl">{formatTons(scope2T, 2)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Purchased electricity</CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 3</CardDescription>
                <CardTitle className="text-xl">{formatTons(scope3T, 2)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">Value chain</CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Evidence Coverage</CardDescription>
                <CardTitle className="text-xl">
                  {coveragePct !== undefined ? `${coveragePct}%` : '—'}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {gapsQuery.data
                  ? `${gapsQuery.data.coverage.covered_buckets}/${gapsQuery.data.coverage.applicable_buckets} intervals`
                  : 'Run gap scan'}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Gaps & Approvals</CardDescription>
                <CardTitle className="text-xl flex items-center gap-2">
                  <span className={openCritical > 0 ? 'text-red-600' : ''}>{openGapsTotal}</span>
                  <span className="text-xs font-normal text-muted-foreground">
                    gaps · {pendingApprovalFlag} pending
                  </span>
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {openCritical} critical · {unresolvedHigh} high
              </CardContent>
            </Card>
          </div>

          {/* Recharts Analytics Grid */}
          <div className="grid gap-4 lg:grid-cols-3">
            {/* Monthly Trend */}
            <Card className="cl-card-shadow lg:col-span-2">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Monthly Calculated Emissions Trend</CardTitle>
                <CardDescription>
                  Derived strictly from deterministic backend CalculationResult totals (tCO2e)
                </CardDescription>
              </CardHeader>
              <CardContent className="h-64">
                {monthlyData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground border border-dashed rounded-lg">
                    Run calculations on verified dated activities to populate monthly emissions trend.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={monthlyData}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="month" tick={{ fontSize: 12 }} />
                      <YAxis tick={{ fontSize: 12 }} />
                      <Tooltip />
                      <Bar dataKey="tco2e" name="tCO2e" fill="#059669" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            {/* Scope Breakdown */}
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Scope Breakdown</CardTitle>
                <CardDescription>GHG Protocol Scope 1 / 2 / 3 share</CardDescription>
              </CardHeader>
              <CardContent className="h-64">
                {scopeChartData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground border border-dashed rounded-lg">
                    No Scope 1/2/3 calculated totals yet.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={scopeChartData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={48}
                        outerRadius={78}
                        paddingAngle={3}
                      >
                        {scopeChartData.map((_, idx) => (
                          <Cell key={idx} fill={SCOPE_COLORS[idx % SCOPE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Activity-wise + Period Comparison */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Activity-Category Emissions</CardTitle>
                <CardDescription>Deterministic tCO2e grouped by activity source</CardDescription>
              </CardHeader>
              <CardContent className="h-60">
                {activityBreakdownData.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground border border-dashed rounded-lg">
                    No activity-level calculated results available yet.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={activityBreakdownData} layout="vertical">
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis type="number" tick={{ fontSize: 11 }} />
                      <YAxis dataKey="name" type="category" width={120} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="tco2e" name="tCO2e" fill="#0d9488" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Reporting Period Comparison</CardTitle>
                <CardDescription>Cross-period calculation runs across this organization</CardDescription>
              </CardHeader>
              <CardContent className="h-60">
                {periodComparisonData.length < 2 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground border border-dashed rounded-lg px-4 text-center">
                    Historical comparison appears automatically when two or more reporting periods have completed calculation runs.
                  </div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={periodComparisonData}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="tco2e" name="tCO2e" fill="#047857" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Operational Feed Grid: Recent Uploads, Recent Calcs, Open Critical Gaps, Pending Approvals & Audit Events */}
          <div className="grid gap-4 lg:grid-cols-2">
            {/* Recent Evidence Uploads */}
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2 flex flex-row items-center justify-between">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <FileText className="h-4 w-4 text-primary" /> Recent Evidence Uploads
                  </CardTitle>
                </div>
                <Link to="/evidence" className="text-xs font-medium text-primary hover:underline flex items-center gap-1">
                  Manage <ArrowRight className="h-3 w-3" />
                </Link>
              </CardHeader>
              <CardContent>
                {(evidenceQuery.data?.items ?? []).length === 0 ? (
                  <p className="text-xs text-muted-foreground py-3">No evidence uploaded for this period.</p>
                ) : (
                  <div className="divide-y text-xs">
                    {evidenceQuery.data!.items.slice(0, 5).map((ev) => (
                      <div key={ev.id} className="py-2 flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-medium truncate">{ev.original_name}</div>
                          <div className="text-muted-foreground uppercase">{ev.file_type}</div>
                        </div>
                        <Badge variant="outline">{ev.latest_job_status || 'uploaded'}</Badge>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Recent Calculations */}
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2 flex flex-row items-center justify-between">
                <div>
                  <CardTitle className="text-base flex items-center gap-2">
                    <Calculator className="h-4 w-4 text-primary" /> Recent Calculation Runs
                  </CardTitle>
                </div>
                <Link to="/calculations" className="text-xs font-medium text-primary hover:underline flex items-center gap-1">
                  Worksheet <ArrowRight className="h-3 w-3" />
                </Link>
              </CardHeader>
              <CardContent>
                {(runsQuery.data?.items ?? []).length === 0 ? (
                  <p className="text-xs text-muted-foreground py-3">No calculation runs executed yet.</p>
                ) : (
                  <div className="divide-y text-xs">
                    {runsQuery.data!.items.slice(0, 5).map((run) => (
                      <div key={run.id} className="py-2 flex items-center justify-between gap-2">
                        <div>
                          <div className="font-medium">
                            {formatTons(run.total_emissions_t_co2e, 4)} tCO2e ({run.matched_count}/{run.total_records_processed} matched)
                          </div>
                          <div className="text-muted-foreground">
                            {new Date(run.started_at).toLocaleString()}
                          </div>
                        </div>
                        <Badge variant={run.status === 'completed' ? 'success' : 'warning'}>
                          {run.status}
                        </Badge>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Open Critical & High Gaps */}
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2 flex flex-row items-center justify-between">
                <CardTitle className="text-base flex items-center gap-2">
                  <AlertOctagon className="h-4 w-4 text-red-600" /> Open Blocking Gaps
                </CardTitle>
                <Link to="/exceptions" className="text-xs font-medium text-primary hover:underline flex items-center gap-1">
                  Review Gaps <ArrowRight className="h-3 w-3" />
                </Link>
              </CardHeader>
              <CardContent>
                {(gapsQuery.data?.gaps ?? []).filter((g) => g.status === 'OPEN' || g.status === 'REOPENED').length === 0 ? (
                  <div className="flex items-center gap-2 py-3 text-xs text-emerald-700 dark:text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" /> Zero open blocking gaps recorded.
                  </div>
                ) : (
                  <div className="divide-y text-xs">
                    {(gapsQuery.data?.gaps ?? [])
                      .filter((g) => g.status === 'OPEN' || g.status === 'REOPENED')
                      .slice(0, 5)
                      .map((g) => (
                        <div key={g.id} className="py-2 flex items-center justify-between gap-2">
                          <div className="min-w-0">
                            <div className="font-medium truncate">{g.title}</div>
                            <div className="font-mono text-[11px] text-muted-foreground">{g.issue_type}</div>
                          </div>
                          <Badge variant={g.severity === 'CRITICAL' ? 'destructive' : 'warning'}>
                            {g.severity}
                          </Badge>
                        </div>
                      ))}
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Pending Approvals & Recent Audit Activity */}
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2 flex flex-row items-center justify-between">
                <CardTitle className="text-base flex items-center gap-2">
                  <History className="h-4 w-4 text-primary" /> Approvals & Recent Audit Activity
                </CardTitle>
                <Link to="/audit" className="text-xs font-medium text-primary hover:underline flex items-center gap-1">
                  Approvals <ArrowRight className="h-3 w-3" />
                </Link>
              </CardHeader>
              <CardContent className="space-y-3 text-xs">
                {ws && (
                  <div className="flex items-center justify-between rounded-lg border bg-muted/40 p-2.5">
                    <div className="flex items-center gap-2">
                      <ClipboardCheck className="h-4 w-4 text-primary" />
                      <span>Active Worksheet v{ws.version_number}</span>
                    </div>
                    <Badge variant={ws.is_stale ? 'warning' : 'outline'}>
                      {ws.workflow_status}{ws.is_stale ? ' (STALE)' : ''}
                    </Badge>
                  </div>
                )}
                {(historyQuery.data?.events ?? []).length === 0 ? (
                  <p className="text-muted-foreground">No workflow audit events recorded for this period yet.</p>
                ) : (
                  <div className="divide-y">
                    {historyQuery.data!.events.slice(0, 4).map((ev) => (
                      <div key={ev.id} className="py-1.5 flex items-center justify-between gap-2">
                        <span className="truncate">
                          <strong className="font-mono">{ev.event_type}</strong> · {ev.message}
                        </span>
                        <span className="text-muted-foreground shrink-0">
                          {new Date(ev.created_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Core Architectural Guarantee */}
          <Card className="border-emerald-200 bg-emerald-50/50 dark:border-emerald-900 dark:bg-emerald-950/20">
            <CardContent className="py-3.5 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-primary shrink-0" />
                <span>
                  <strong>Deterministic Engine Guarantee:</strong> AI handles multimodal extraction only; all emissions math runs in Python <code className="font-mono">Decimal</code> against approved emission factor sets.
                </span>
              </div>
              <div className="flex gap-2">
                <Button variant="outline" size="sm" asChild>
                  <Link to="/ledger"><BookOpen className="mr-1.5 h-3.5 w-3.5" /> Ledger</Link>
                </Button>
                <Button variant="outline" size="sm" asChild>
                  <Link to="/analytics"><Activity className="mr-1.5 h-3.5 w-3.5" /> Analytics</Link>
                </Button>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
