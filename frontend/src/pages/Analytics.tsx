import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  Calculator,
  CheckCircle2,
  ExternalLink,
  Gauge,
  Layers,
  Plus,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { useToast } from '@/contexts/ToastContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import {
  useAnalyticsCategoryBreakdown,
  useAnalyticsIntensity,
  useAnalyticsMonthlyTrend,
  useAnalyticsOverview,
  useAnalyticsPeriodComparison,
  useAnalyticsScopeBreakdown,
  useAnalyticsTopSources,
  useAnalyticsYearOnYear,
  useCalculationRuns,
} from '@/hooks/useCarbonQueries'
import { api, apiOrThrow } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { Dialog } from '@/components/ui/dialog'
import { AuthRequiredBanner, EmptyState, ErrorState } from '@/components/ui/empty-state'
import { KpiGridSkeleton } from '@/components/ui/skeleton'

const SCOPE_COLORS = ['#059669', '#0284c7', '#d97706', '#94a3b8']

export function Analytics() {
  const navigate = useNavigate()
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
    preferences,
  } = useWorkspace()

  const [selectedRunId, setSelectedRunId] = useState<string>('')
  const [topPage, setTopPage] = useState<number>(1)

  // Modals: Classify Unclassified Activity, Scope 3 Applicability, Intensity Metric
  const [classifyActivityId, setClassifyActivityId] = useState<string | null>(null)
  const [ownershipControl, setOwnershipControl] = useState<string>('owned_controlled')
  const [analystScope, setAnalystScope] = useState<string>('')
  const [scope3CatNum, setScope3CatNum] = useState<string>('1')
  const [clsMethodology, setClsMethodology] = useState<string>('')

  const [scope3ModalOpen, setScope3ModalOpen] = useState<boolean>(false)
  const [editCatNumber, setEditCatNumber] = useState<number>(1)
  const [editCatStatus, setEditCatStatus] = useState<string>('APPLICABLE')
  const [editCatJustification, setEditCatJustification] = useState<string>('')
  const [editCatMethodology, setEditCatMethodology] = useState<string>('')

  const [intensityModalOpen, setIntensityModalOpen] = useState<boolean>(false)
  const [metricName, setMetricName] = useState<string>('Production Carbon Intensity')
  const [numeratorScope, setNumeratorScope] = useState<string>('all')
  const [denomValue, setDenomValue] = useState<string>('')
  const [denomUnit, setDenomUnit] = useState<string>('tonne_production')
  const [denomRef, setDenomRef] = useState<string>('')
  const [denomMethodology, setDenomMethodology] = useState<string>('')

  const runsQuery = useCalculationRuns(selectedOrgId, selectedPeriodId)
  const runIdParam = selectedRunId || undefined

  const overviewQuery = useAnalyticsOverview(selectedOrgId, selectedPeriodId, runIdParam)
  const scopeQuery = useAnalyticsScopeBreakdown(selectedOrgId, selectedPeriodId, runIdParam)
  const monthlyQuery = useAnalyticsMonthlyTrend(selectedOrgId, selectedPeriodId, runIdParam)
  const categoryQuery = useAnalyticsCategoryBreakdown(selectedOrgId, selectedPeriodId, runIdParam)
  const topSourcesQuery = useAnalyticsTopSources(selectedOrgId, selectedPeriodId, runIdParam, topPage)
  const periodCompQuery = useAnalyticsPeriodComparison(selectedOrgId)
  const yoyQuery = useAnalyticsYearOnYear(selectedOrgId, selectedPeriodId)
  const intensityQuery = useAnalyticsIntensity(selectedOrgId, selectedPeriodId, runIdParam)

  const classifyMutation = useMutation({
    mutationFn: () => {
      if (!classifyActivityId) throw new Error('No activity selected')
      return apiOrThrow(
        api.post(`/api/activities/${classifyActivityId}/classify-scope`, {
          ownership_control: ownershipControl || undefined,
          analyst_scope: analystScope || undefined,
          scope3_category_number:
            analystScope === 'scope_3' ? Number(scope3CatNum) : undefined,
          methodology: clsMethodology.trim() || undefined,
        }),
      )
    },
    onSuccess: () => {
      toast.success('Scope classification recorded', 'Analytics refreshed deterministically.')
      setClassifyActivityId(null)
      qc.invalidateQueries({ queryKey: ['analytics-overview'] })
      qc.invalidateQueries({ queryKey: ['analytics-scope-breakdown'] })
      qc.invalidateQueries({ queryKey: ['analytics-monthly-trend'] })
      qc.invalidateQueries({ queryKey: ['analytics-category-breakdown'] })
      qc.invalidateQueries({ queryKey: ['analytics-top-sources'] })
    },
    onError: (err) => toast.error('Classification failed', (err as Error).message),
  })

  const scope3UpdateMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.put(
          `/api/scope3/category-status/${editCatNumber}?organization_id=${encodeURIComponent(selectedOrgId)}`,
          {
            reporting_period_id: selectedPeriodId || undefined,
            applicability_status: editCatStatus,
            justification: editCatJustification.trim() || undefined,
            methodology: editCatMethodology.trim() || undefined,
          },
        ),
      ),
    onSuccess: () => {
      toast.success('Scope 3 category updated', `Category ${editCatNumber} saved.`)
      setScope3ModalOpen(false)
      qc.invalidateQueries({ queryKey: ['analytics-scope-breakdown'] })
    },
    onError: (err) => toast.error('Update failed', (err as Error).message),
  })

  const createIntensityMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post('/api/analytics/intensity', {
          organization_id: selectedOrgId,
          reporting_period_id: selectedPeriodId,
          metric_name: metricName.trim(),
          numerator_scope: numeratorScope,
          denominator_value: denomValue.trim() ? denomValue.trim() : null,
          denominator_unit: denomUnit.trim(),
          source_reference: denomRef.trim() || undefined,
          methodology: denomMethodology.trim() || undefined,
        }),
      ),
    onSuccess: () => {
      toast.success('Intensity denominator saved', 'Requires verification before reporting KPI.')
      setIntensityModalOpen(false)
      setDenomValue('')
      qc.invalidateQueries({ queryKey: ['analytics-intensity'] })
    },
    onError: (err) => toast.error('Failed to add intensity metric', (err as Error).message),
  })

  const verifyIntensityMutation = useMutation({
    mutationFn: (metricId: string) =>
      apiOrThrow(api.post(`/api/analytics/intensity/${metricId}/verify`, {})),
    onSuccess: () => {
      toast.success('Intensity metric verified', 'Verified KPI computed cleanly.')
      qc.invalidateQueries({ queryKey: ['analytics-intensity'] })
    },
    onError: (err) => toast.error('Verification failed', (err as Error).message),
  })

  const ov = overviewQuery.data
  const precision = preferences.decimalPrecision

  const scopePieData = (scopeQuery.data?.scopes ?? [])
    .filter((s) => Number(s.t_co2e) > 0)
    .map((s) => ({
      name: s.scope.replace(/_/g, ' ').toUpperCase(),
      value: Number(s.t_co2e),
      rawScope: s.scope,
    }))

  const monthlyLineData = (monthlyQuery.data?.points ?? []).map((p) => ({
    month: p.month,
    Total: Number(p.total_t_co2e),
    'Scope 1': Number(p.scope1_t_co2e),
    'Scope 2': Number(p.scope2_t_co2e),
    'Scope 3': Number(p.scope3_t_co2e),
  }))

  const categoryBarData = (categoryQuery.data?.categories ?? []).map((c) => ({
    activity_type: c.activity_type,
    scope: c.scope,
    tco2e: Number(c.t_co2e),
    record_count: c.record_count,
  }))

  const yoy = yoyQuery.data

  const drillToLedger = (activityType?: string) => {
    if (!activityType) {
      navigate('/ledger')
      return
    }
    navigate(`/ledger?activity_type=${encodeURIComponent(activityType)}`)
  }

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Carbon Analytics & Scope 1/2/3</h1>
          <p className="text-sm text-muted-foreground">
            Auditable Scope 1/2/3 classification, Scope 3 Categories 1–15, monthly trends, YoY comparisons, and verified intensity KPIs.
          </p>
        </div>
        {isAuthenticated && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Analytics reporting period"
              value={selectedPeriodId}
              onChange={(e) => {
                setSelectedPeriodId(e.target.value)
                setSelectedRunId('')
                setTopPage(1)
              }}
              className="rounded-md border bg-background px-2.5 py-1.5 text-xs font-medium"
            >
              {periods.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.start_date} – {p.end_date})
                </option>
              ))}
            </select>

            <select
              aria-label="Calculation version selector"
              value={selectedRunId}
              onChange={(e) => setSelectedRunId(e.target.value)}
              className="rounded-md border bg-background px-2.5 py-1.5 text-xs font-medium"
            >
              <option value="">Baseline (Approved / Latest Run)</option>
              {(runsQuery.data?.items ?? []).map((run) => (
                <option key={run.id} value={run.id}>
                  Run {run.id.slice(0, 8)} · {run.status} ({Number(run.total_emissions_t_co2e).toFixed(2)} t)
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Architectural Methodological Legend */}
      <Card className="border-border bg-muted/30">
        <CardContent className="py-3 flex flex-wrap gap-2.5 text-xs">
          <Badge variant="outline" className="gap-1.5 bg-background">
            <BookOpen className="h-3 w-3 text-blue-600" /> Measured Activity = Source Ledger Input
          </Badge>
          <Badge variant="outline" className="gap-1.5 bg-background">
            <Calculator className="h-3 w-3 text-emerald-600" /> Emissions Totals = Deduplicated Python Decimal Runs
          </Badge>
          <Badge variant="outline" className="gap-1.5 bg-background">
            <Sparkles className="h-3 w-3 text-purple-600" /> AI Parsing Only (Scope Assigned Deterministically)
          </Badge>
        </CardContent>
      </Card>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && overviewQuery.isError && (
        <ErrorState
          message={(overviewQuery.error as Error).message}
          onRetry={() => overviewQuery.refetch()}
        />
      )}

      {isAuthenticated && overviewQuery.isLoading && <KpiGridSkeleton count={4} />}

      {isAuthenticated && ov && (
        <>
          {/* Data Completeness & Quality Warnings */}
          {ov.data_quality_warnings.length > 0 && (
            <Card className="border-amber-300 bg-amber-50/70 dark:border-amber-800 dark:bg-amber-950/30">
              <CardContent className="py-3.5 space-y-1.5 text-xs text-amber-900 dark:text-amber-200">
                <div className="flex items-center gap-2 font-semibold">
                  <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                  Data Quality & Completeness Notices ({ov.data_quality_warnings.length})
                </div>
                <ul className="list-disc pl-5 space-y-0.5">
                  {ov.data_quality_warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
                {ov.unclassified_count > 0 && canWrite && (
                  <div className="pt-1 flex flex-wrap gap-2">
                    {ov.unclassified_activity_ids.slice(0, 4).map((aid) => (
                      <Button
                        key={aid}
                        size="sm"
                        variant="outline"
                        onClick={() => setClassifyActivityId(aid)}
                      >
                        Classify Unclassified ({aid.slice(0, 8)})
                      </Button>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          {/* KPI Cards */}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <div className="flex items-center justify-between">
                  <CardDescription>Total Emissions</CardDescription>
                  <Badge variant={ov.is_approved_baseline ? 'success' : 'warning'}>
                    {ov.is_approved_baseline ? 'Approved Baseline' : 'Draft Data'}
                  </Badge>
                </div>
                <CardTitle className="text-2xl text-primary">
                  {Number(ov.total_emissions_t_co2e).toFixed(precision)} tCO2e
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {Number(ov.total_emissions_kg_co2e).toLocaleString()} kgCO2e · {ov.record_count} record(s)
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 1 (Direct)</CardDescription>
                <CardTitle className="text-xl">{Number(ov.scope1_t_co2e).toFixed(precision)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {ov.scope1_pct}% of inventory
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 2 (Purchased Energy)</CardDescription>
                <CardTitle className="text-xl">{Number(ov.scope2_t_co2e).toFixed(precision)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {ov.scope2_pct}% of inventory
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Scope 3 (Value Chain)</CardDescription>
                <CardTitle className="text-xl">{Number(ov.scope3_t_co2e).toFixed(precision)} t</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {ov.scope3_pct}% of inventory
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Completeness & Unclassified</CardDescription>
                <CardTitle className="text-xl flex items-center gap-2">
                  <span>{ov.completeness_pct}%</span>
                  {ov.unclassified_count > 0 && (
                    <Badge variant="destructive">{ov.unclassified_count} Unclassified</Badge>
                  )}
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {ov.excluded_duplicate_count} duplicate(s) excluded
              </CardContent>
            </Card>
          </div>

          {ov.record_count === 0 ? (
            <EmptyState
              icon={<BarChart3 className="h-10 w-10" />}
              title="No calculation results in this period"
              description="Run deterministic calculations on verified activities to populate Scope 1/2/3 breakdowns, monthly trends, and intensity KPIs."
            />
          ) : (
            <>
              {/* Scope Pie + Monthly Line Chart */}
              <div className="grid gap-4 lg:grid-cols-3">
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Scope Distribution</CardTitle>
                    <CardDescription>GHG Protocol Scope 1 / 2 / 3 share (tCO2e)</CardDescription>
                  </CardHeader>
                  <CardContent className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={scopePieData}
                          dataKey="value"
                          nameKey="name"
                          innerRadius={45}
                          outerRadius={78}
                        >
                          {scopePieData.map((_, idx) => (
                            <Cell key={idx} fill={SCOPE_COLORS[idx % SCOPE_COLORS.length]} />
                          ))}
                        </Pie>
                        <Tooltip />
                        <Legend />
                      </PieChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>

                <Card className="cl-card-shadow lg:col-span-2">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Monthly Emissions Trend (Line Chart)</CardTitle>
                    <CardDescription>Multi-scope tCO2e trajectory across billing months</CardDescription>
                  </CardHeader>
                  <CardContent className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={monthlyLineData}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                        <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                        <YAxis tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Legend />
                        <Line type="monotone" dataKey="Total" stroke="#059669" strokeWidth={2.5} />
                        <Line type="monotone" dataKey="Scope 1" stroke="#16a34a" strokeDasharray="4 4" />
                        <Line type="monotone" dataKey="Scope 2" stroke="#0284c7" />
                        <Line type="monotone" dataKey="Scope 3" stroke="#d97706" />
                      </LineChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>
              </div>

              {/* Activity Category Bar Chart (Click Drill-down) + YoY Comparison */}
              <div className="grid gap-4 lg:grid-cols-2">
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-2">
                    <CardTitle className="text-base">Activity Category Breakdown (Click to Drill Down)</CardTitle>
                    <CardDescription>Click any bar to inspect underlying Source Ledger records</CardDescription>
                  </CardHeader>
                  <CardContent className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={categoryBarData} layout="vertical">
                        <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                        <XAxis type="number" tick={{ fontSize: 11 }} />
                        <YAxis dataKey="activity_type" type="category" width={125} tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Bar
                          dataKey="tco2e"
                          name="tCO2e"
                          fill="#059669"
                          radius={[0, 4, 4, 0]}
                          cursor="pointer"
                          onClick={(entry) => {
                            const payload = (entry as unknown as { payload?: { activity_type?: string } })?.payload
                            if (payload?.activity_type) {
                              drillToLedger(payload.activity_type)
                            }
                          }}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </CardContent>
                </Card>

                {/* Year-on-Year Comparison */}
                <Card className="cl-card-shadow">
                  <CardHeader className="pb-2">
                    <CardTitle className="flex items-center gap-2 text-base">
                      <TrendingUp className="h-4 w-4 text-primary" /> Year-on-Year Comparison
                    </CardTitle>
                    <CardDescription>
                      Compares current period vs prior baseline with strict reliability diagnostics
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="space-y-3 text-xs">
                    {!yoy ? (
                      <p className="text-muted-foreground">Loading comparison…</p>
                    ) : !yoy.baseline_available ? (
                      <div className="rounded-lg border border-dashed p-4 text-muted-foreground">
                        {yoy.comparison_warnings[0] || 'No previous period baseline available.'}
                      </div>
                    ) : (
                      <>
                        <div className="grid grid-cols-3 gap-3 rounded-lg border bg-muted/30 p-3">
                          <div>
                            <div className="text-muted-foreground">{yoy.previous_period_name}</div>
                            <div className="text-base font-semibold">
                              {Number(yoy.previous_emissions_t_co2e || 0).toFixed(precision)} t
                            </div>
                          </div>
                          <div>
                            <div className="text-muted-foreground">{yoy.current_period_name}</div>
                            <div className="text-base font-semibold">
                              {Number(yoy.current_emissions_t_co2e || 0).toFixed(precision)} t
                            </div>
                          </div>
                          <div>
                            <div className="text-muted-foreground">YoY Change</div>
                            <div className="text-base font-bold flex items-center gap-1">
                              {yoy.percentage_change === null || yoy.percentage_change === undefined ? (
                                <span className="text-muted-foreground">N/A</span>
                              ) : Number(yoy.percentage_change) <= 0 ? (
                                <span className="text-emerald-600 flex items-center">
                                  <ArrowDownRight className="h-4 w-4" />
                                  {yoy.percentage_change}%
                                </span>
                              ) : (
                                <span className="text-amber-600 flex items-center">
                                  <ArrowUpRight className="h-4 w-4" />+{yoy.percentage_change}%
                                </span>
                              )}
                            </div>
                          </div>
                        </div>

                        {yoy.comparison_warnings.length > 0 && (
                          <div className="rounded-lg border border-amber-300 bg-amber-50/70 p-2.5 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200 space-y-1">
                            <div className="font-semibold flex items-center gap-1.5">
                              <AlertTriangle className="h-3.5 w-3.5" /> Comparability Warnings
                            </div>
                            <ul className="list-disc pl-4 space-y-0.5">
                              {yoy.comparison_warnings.map((w, idx) => (
                                <li key={idx}>{w}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </>
                    )}

                    {(periodCompQuery.data?.periods ?? []).length > 1 && (
                      <div className="h-36 pt-1">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={periodCompQuery.data!.periods}>
                            <CartesianGrid strokeDasharray="3 3" opacity={0.2} />
                            <XAxis dataKey="period_name" tick={{ fontSize: 10 }} />
                            <YAxis tick={{ fontSize: 10 }} />
                            <Tooltip />
                            <Bar dataKey="total_t_co2e" name="Total tCO2e" fill="#047857" radius={[4, 4, 0, 0]} />
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                    )}
                  </CardContent>
                </Card>
              </div>
            </>
          )}

          {/* Top Emission Sources Table */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Top Emission Sources (Provenance Drill-Down)</CardTitle>
              <CardDescription>Ranked calculation results with linked evidence locators</CardDescription>
            </CardHeader>
            <CardContent>
              {(topSourcesQuery.data?.items ?? []).length === 0 ? (
                <p className="text-xs text-muted-foreground py-3">No ranked emission sources yet.</p>
              ) : (
                <ResponsiveTable>
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                        <th className="py-2.5 px-3">Activity & Supplier</th>
                        <th className="py-2.5 px-3">Scope / Cat</th>
                        <th className="py-2.5 px-3">Factor & Version</th>
                        <th className="py-2.5 px-3">Source Locator</th>
                        <th className="py-2.5 px-3 text-right">Share</th>
                        <th className="py-2.5 px-3 text-right">tCO2e</th>
                        <th className="py-2.5 px-3 text-right">Inspect</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {topSourcesQuery.data!.items.map((src) => (
                        <tr key={src.calculation_result_id} className="hover:bg-muted/20">
                          <td className="py-2.5 px-3">
                            <div className="font-medium capitalize">{src.activity_type.replace(/_/g, ' ')}</div>
                            {src.supplier_name && <div className="text-muted-foreground">{src.supplier_name}</div>}
                          </td>
                          <td className="py-2.5 px-3">
                            <Badge variant={src.scope === 'UNCLASSIFIED' ? 'destructive' : 'outline'}>
                              {src.scope}
                              {src.scope3_category_number ? ` · Cat ${src.scope3_category_number}` : ''}
                            </Badge>
                          </td>
                          <td className="py-2.5 px-3">
                            {src.factor_name || '—'} ({src.factor_version || '—'})
                          </td>
                          <td className="py-2.5 px-3 font-mono">{src.source_locator || '—'}</td>
                          <td className="py-2.5 px-3 text-right">{src.pct_of_total}%</td>
                          <td className="py-2.5 px-3 text-right font-semibold">{src.t_co2e}</td>
                          <td className="py-2.5 px-3 text-right">
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => drillToLedger(src.activity_type)}
                            >
                              <ExternalLink className="h-3.5 w-3.5" />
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

          {/* Emissions Intensity Cards */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-2 flex flex-row items-center justify-between gap-2">
              <div>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Gauge className="h-4 w-4 text-primary" /> Emissions Intensity Metrics
                </CardTitle>
                <CardDescription>
                  Computed strictly from verified organizational denominator values (never estimated).
                </CardDescription>
              </div>
              {canWrite && selectedPeriodId && (
                <Button size="sm" variant="outline" onClick={() => setIntensityModalOpen(true)}>
                  <Plus className="mr-1.5 h-3.5 w-3.5" /> Add Intensity Denominator
                </Button>
              )}
            </CardHeader>
            <CardContent>
              {(intensityQuery.data?.metrics ?? []).length === 0 ? (
                <p className="text-xs text-muted-foreground py-2">
                  No verified production or revenue intensity denominators recorded for this period.
                </p>
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {intensityQuery.data!.metrics.map((m) => (
                    <div key={m.id} className="rounded-lg border p-3.5 text-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-sm">{m.metric_name}</span>
                        <Badge variant={m.status === 'AVAILABLE' ? 'success' : 'warning'}>
                          {m.status}
                        </Badge>
                      </div>
                      {m.status === 'AVAILABLE' ? (
                        <div className="text-lg font-bold text-primary">
                          {Number(m.result_kg_co2e_per_unit || 0).toFixed(4)} {m.result_unit}
                        </div>
                      ) : (
                        <div className="text-amber-700 dark:text-amber-300">
                          {m.status_reason || 'Unavailable'}
                        </div>
                      )}
                      <div className="flex items-center justify-between text-muted-foreground">
                        <span>
                          Denominator: {m.denominator_value ?? 'Missing'} {m.denominator_unit}
                        </span>
                        {!m.is_verified && canAudit && m.denominator_value && Number(m.denominator_value) > 0 && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => verifyIntensityMutation.mutate(m.id)}
                          >
                            <ShieldCheck className="mr-1 h-3 w-3" /> Verify Denominator
                          </Button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          {/* GHG Protocol Scope 3 Categories (1–15) */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <Layers className="h-4 w-4 text-primary" /> GHG Protocol Scope 3 Categories (1–15)
              </CardTitle>
              <CardDescription>
                Mark categories applicable, not applicable with documented reasoning, or not yet assessed.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ResponsiveTable>
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                      <th className="py-2 px-3">#</th>
                      <th className="py-2 px-3">Category</th>
                      <th className="py-2 px-3">Status</th>
                      <th className="py-2 px-3">Methodology / Justification</th>
                      <th className="py-2 px-3 text-right">tCO2e</th>
                      {canWrite && <th className="py-2 px-3 text-right">Assess</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {(scopeQuery.data?.scope3_categories ?? []).map((cat) => (
                      <tr key={cat.category_number} className="hover:bg-muted/20">
                        <td className="py-2 px-3 font-mono font-semibold">{cat.category_number}</td>
                        <td className="py-2 px-3">
                          <div className="font-medium">{cat.category_name}</div>
                          <div className="text-[11px] text-muted-foreground capitalize">{cat.direction}</div>
                        </td>
                        <td className="py-2 px-3">
                          <Badge
                            variant={
                              cat.applicability_status === 'APPLICABLE'
                                ? 'success'
                                : cat.applicability_status === 'NOT_APPLICABLE'
                                  ? 'secondary'
                                  : 'outline'
                            }
                          >
                            {cat.applicability_status}
                          </Badge>
                        </td>
                        <td className="py-2 px-3 text-muted-foreground">
                          {cat.methodology || cat.justification || '—'}
                        </td>
                        <td className="py-2 px-3 text-right font-semibold">{cat.t_co2e}</td>
                        {canWrite && (
                          <td className="py-2 px-3 text-right">
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() => {
                                setEditCatNumber(cat.category_number)
                                setEditCatStatus(cat.applicability_status)
                                setEditCatJustification(cat.justification || '')
                                setEditCatMethodology(cat.methodology || '')
                                setScope3ModalOpen(true)
                              }}
                            >
                              Update
                            </Button>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ResponsiveTable>
            </CardContent>
          </Card>

          <div className="flex justify-end">
            <Button variant="outline" size="sm" asChild>
              <Link to="/ledger">
                <CheckCircle2 className="mr-1.5 h-3.5 w-3.5" /> Inspect Full Source Ledger
              </Link>
            </Button>
          </div>
        </>
      )}

      {/* Classify Unclassified Activity Modal */}
      <Dialog
        open={Boolean(classifyActivityId)}
        onClose={() => setClassifyActivityId(null)}
        title="Classify Activity Scope"
        description="Deterministic rules require explicit ownership/control and methodology context — never activity name alone."
        maxWidthClass="max-w-md"
      >
        <div className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Ownership & Control Context</label>
            <select
              value={ownershipControl}
              onChange={(e) => setOwnershipControl(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            >
              <option value="owned_controlled">Owned / Controlled Asset (Scope 1/2)</option>
              <option value="purchased_energy">Purchased Grid Electricity / Steam (Scope 2)</option>
              <option value="value_chain_upstream">Upstream Value Chain / Supplier (Scope 3)</option>
              <option value="value_chain_downstream">Downstream Value Chain (Scope 3)</option>
              <option value="leased_upstream">Upstream Leased Asset (Scope 3 Cat 8)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Explicit Analyst Scope (Optional)</label>
            <select
              value={analystScope}
              onChange={(e) => setAnalystScope(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            >
              <option value="">Auto-evaluate deterministic rules</option>
              <option value="scope_1">Scope 1 (Direct)</option>
              <option value="scope_2">Scope 2 (Purchased Energy)</option>
              <option value="scope_3">Scope 3 (Value Chain)</option>
            </select>
          </div>
          {analystScope === 'scope_3' && (
            <div>
              <label className="mb-1 block font-medium text-muted-foreground">Scope 3 Category (1–15)</label>
              <input
                type="number"
                min={1}
                max={15}
                value={scope3CatNum}
                onChange={(e) => setScope3CatNum(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-xs"
              />
            </div>
          )}
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Documented Methodology</label>
            <input
              value={clsMethodology}
              onChange={(e) => setClsMethodology(e.target.value)}
              placeholder="e.g. GHG Protocol Operational Control"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={() => setClassifyActivityId(null)}>Cancel</Button>
            <Button size="sm" onClick={() => classifyMutation.mutate()} disabled={classifyMutation.isPending}>
              Save Classification
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Update Scope 3 Category Applicability Modal */}
      <Dialog
        open={scope3ModalOpen}
        onClose={() => setScope3ModalOpen(false)}
        title={`Scope 3 Category ${editCatNumber} Assessment`}
        maxWidthClass="max-w-md"
      >
        <div className="space-y-3 text-xs">
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Applicability Status</label>
            <select
              value={editCatStatus}
              onChange={(e) => setEditCatStatus(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            >
              <option value="APPLICABLE">APPLICABLE</option>
              <option value="NOT_APPLICABLE">NOT_APPLICABLE (Requires Justification)</option>
              <option value="NOT_ASSESSED">NOT_ASSESSED</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Methodology</label>
            <input
              value={editCatMethodology}
              onChange={(e) => setEditCatMethodology(e.target.value)}
              placeholder="e.g. Spend-based / Supplier-specific"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Justification / Notes</label>
            <textarea
              rows={3}
              value={editCatJustification}
              onChange={(e) => setEditCatJustification(e.target.value)}
              placeholder="Document reasoning if marking NOT_APPLICABLE…"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={() => setScope3ModalOpen(false)}>Cancel</Button>
            <Button size="sm" onClick={() => scope3UpdateMutation.mutate()} disabled={scope3UpdateMutation.isPending}>
              Save Assessment
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Add Verified Intensity Metric Modal */}
      <Dialog
        open={intensityModalOpen}
        onClose={() => setIntensityModalOpen(false)}
        title="Add Emissions Intensity Denominator"
        description="Supply verified production or revenue denominator data. Never estimated automatically."
        maxWidthClass="max-w-md"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault()
            createIntensityMutation.mutate()
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Metric Name</label>
            <input
              value={metricName}
              onChange={(e) => setMetricName(e.target.value)}
              required
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block font-medium text-muted-foreground">Numerator Scope</label>
              <select
                value={numeratorScope}
                onChange={(e) => setNumeratorScope(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-xs"
              >
                <option value="all">All Scopes</option>
                <option value="scope_1">Scope 1</option>
                <option value="scope_2">Scope 2</option>
                <option value="scope_3">Scope 3</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block font-medium text-muted-foreground">Denominator Unit</label>
              <input
                value={denomUnit}
                onChange={(e) => setDenomUnit(e.target.value)}
                required
                className="w-full rounded-md border bg-background px-3 py-2 text-xs"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Denominator Value (Leave empty if unavailable)</label>
            <input
              type="number"
              step="any"
              min="0"
              value={denomValue}
              onChange={(e) => setDenomValue(e.target.value)}
              placeholder="e.g. 5000"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Source Evidence Reference</label>
            <input
              value={denomRef}
              onChange={(e) => setDenomRef(e.target.value)}
              placeholder="e.g. Audited Annual Output Log Q1"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="mb-1 block font-medium text-muted-foreground">Methodology</label>
            <input
              value={denomMethodology}
              onChange={(e) => setDenomMethodology(e.target.value)}
              placeholder="e.g. Tonnes of finished steel output"
              className="w-full rounded-md border bg-background px-3 py-2 text-xs"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setIntensityModalOpen(false)}>Cancel</Button>
            <Button type="submit" size="sm" disabled={createIntensityMutation.isPending}>
              Save Metric
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  )
}
