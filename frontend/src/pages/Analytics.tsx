import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  BarChart3,
  BookOpen,
  Calculator,
  Download,
  Info,
  Sparkles,
} from 'lucide-react'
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
  useLedgerQuery,
} from '@/hooks/useCarbonQueries'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { AuthRequiredBanner, EmptyState } from '@/components/ui/empty-state'
import { KpiGridSkeleton } from '@/components/ui/skeleton'

const SCOPE_COLORS = ['#059669', '#0284c7', '#d97706']

export function Analytics() {
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrgId,
    periods,
    selectedPeriodId,
    setSelectedPeriodId,
    preferences,
  } = useWorkspace()

  const [scopeFilter, setScopeFilter] = useState<string>('all')

  const periodRunsQuery = useCalculationRuns(selectedOrgId, selectedPeriodId)
  const latestRun = periodRunsQuery.data?.items?.[0] ?? null
  const resultsQuery = useCalculationRunResults(latestRun?.id ?? null)
  const ledgerQuery = useLedgerQuery({ orgId: selectedOrgId, periodId: selectedPeriodId, size: 100 })
  const allOrgRunsQuery = useCalculationRuns(selectedOrgId)

  const ledgerMap = useMemo(() => {
    const map = new Map<string, { activityType: string; month: string; rawQty: string; rawUnit: string }>()
    for (const item of ledgerQuery.data?.items ?? []) {
      map.set(item.id, {
        activityType: item.activity_type || item.evidence_type,
        month: item.date_start ? item.date_start.slice(0, 7) : 'Undated',
        rawQty: item.effective_quantity || item.original_quantity || '—',
        rawUnit: item.effective_unit || item.original_unit || '',
      })
    }
    return map
  }, [ledgerQuery.data])

  const filteredResults = useMemo(() => {
    return (resultsQuery.data?.items ?? []).filter((r) => {
      if (scopeFilter === 'all') return true
      return (r.scope || '').toLowerCase() === scopeFilter.toLowerCase()
    })
  }, [resultsQuery.data, scopeFilter])

  const scopeDistribution = useMemo(() => {
    const totals = new Map<string, number>([
      ['scope_1', 0],
      ['scope_2', 0],
      ['scope_3', 0],
    ])
    for (const r of filteredResults) {
      const s = (r.scope || 'unknown').toLowerCase()
      const val = Number(r.emissions_t_co2e || 0)
      totals.set(s, (totals.get(s) || 0) + val)
    }
    return [
      { name: 'Scope 1', value: Number((totals.get('scope_1') || 0).toFixed(4)) },
      { name: 'Scope 2', value: Number((totals.get('scope_2') || 0).toFixed(4)) },
      { name: 'Scope 3', value: Number((totals.get('scope_3') || 0).toFixed(4)) },
    ].filter((x) => x.value > 0)
  }, [filteredResults])

  const { monthlySeries, categorySeries } = useMemo(() => {
    const mMap = new Map<string, number>()
    const cMap = new Map<string, number>()
    for (const r of filteredResults) {
      const val = Number(r.emissions_t_co2e || 0)
      if (!val) continue
      const meta = ledgerMap.get(r.activity_record_id)
      const month = meta?.month || 'Undated'
      const cat = meta?.activityType || r.factor_name || 'Uncategorized'
      mMap.set(month, (mMap.get(month) || 0) + val)
      cMap.set(cat, (cMap.get(cat) || 0) + val)
    }
    return {
      monthlySeries: Array.from(mMap.entries())
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([month, tco2e]) => ({ month, tco2e: Number(tco2e.toFixed(4)) })),
      categorySeries: Array.from(cMap.entries())
        .map(([category, tco2e]) => ({ category, tco2e: Number(tco2e.toFixed(4)) }))
        .sort((a, b) => b.tco2e - a.tco2e),
    }
  }, [filteredResults, ledgerMap])

  const periodComparison = useMemo(() => {
    const runs = allOrgRunsQuery.data?.items ?? []
    const rows = periods
      .map((p) => {
        const match = runs.find((r) => r.reporting_period_id === p.id)
        if (!match) return null
        return {
          periodId: p.id,
          periodName: p.name,
          tco2e: Number(Number(match.total_emissions_t_co2e || 0).toFixed(4)),
          factorSetId: match.factor_set_id || 'mixed',
          factorVersion: match.factor_set_version || 'custom',
          status: match.status,
        }
      })
      .filter((x): x is NonNullable<typeof x> => x !== null)

    const uniqueFactorSets = new Set(rows.map((r) => `${r.factorSetId}:${r.factorVersion}`))
    const hasMethodologyDrift = uniqueFactorSets.size > 1 || rows.some((r) => r.status !== 'completed')
    return { rows, hasMethodologyDrift }
  }, [periods, allOrgRunsQuery.data])

  const exportCalculationCsv = () => {
    if (filteredResults.length === 0) return
    const headers = [
      'result_id',
      'activity_record_id',
      'scope',
      'measured_qty',
      'measured_unit',
      'normalized_qty',
      'normalized_unit',
      'factor_name',
      'factor_version',
      'factor_value',
      'factor_unit',
      'emissions_t_co2e',
      'calculation_status',
      'source_locator',
    ]
    const csvRows = [
      headers.join(','),
      ...filteredResults.map((r) => {
        const meta = ledgerMap.get(r.activity_record_id)
        return [
          r.id,
          r.activity_record_id,
          r.scope || '',
          meta?.rawQty || '',
          meta?.rawUnit || '',
          r.activity_quantity || '',
          r.activity_unit || '',
          JSON.stringify(r.factor_name || ''),
          JSON.stringify(r.factor_version || ''),
          r.emission_factor_value || '',
          JSON.stringify(r.emission_factor_unit || ''),
          r.emissions_t_co2e || '0',
          r.calculation_status,
          JSON.stringify(r.source_locator || ''),
        ].join(',')
      }),
    ]
    const blob = new Blob([csvRows.join('\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `carbonledger_analytics_${selectedPeriodId || 'period'}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Emissions Analytics</h1>
          <p className="text-sm text-muted-foreground">
            Visualizing verified calculation runs across scopes, billing months, activity categories, and reporting periods.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter scope"
            value={scopeFilter}
            onChange={(e) => setScopeFilter(e.target.value)}
            className="rounded-md border bg-background px-3 py-1.5 text-xs font-medium"
          >
            <option value="all">All Scopes</option>
            <option value="scope_1">Scope 1 Only</option>
            <option value="scope_2">Scope 2 Only</option>
            <option value="scope_3">Scope 3 Only</option>
          </select>
          <Button
            variant="outline"
            size="sm"
            onClick={exportCalculationCsv}
            disabled={filteredResults.length === 0}
          >
            <Download className="mr-1.5 h-3.5 w-3.5" /> Export Displayed CSV
          </Button>
        </div>
      </div>

      {/* Methodological Distinction Legend */}
      <Card className="border-border bg-muted/30">
        <CardContent className="py-3 flex flex-wrap gap-3 text-xs">
          <Badge variant="outline" className="gap-1.5 bg-background">
            <BookOpen className="h-3 w-3 text-blue-600" />
            Measured Activity = Normalized Source Ledger Input
          </Badge>
          <Badge variant="outline" className="gap-1.5 bg-background">
            <Calculator className="h-3 w-3 text-emerald-600" />
            Calculated Emissions = Python Decimal Engine Output (Never Browser Math)
          </Badge>
          <Badge variant="outline" className="gap-1.5 bg-background">
            <Sparkles className="h-3 w-3 text-purple-600" />
            AI Role = Document Parsing Only (Zero Emissions Estimation)
          </Badge>
        </CardContent>
      </Card>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && periodRunsQuery.isLoading && <KpiGridSkeleton count={3} />}

      {isAuthenticated && !periodRunsQuery.isLoading && !latestRun && (
        <EmptyState
          icon={<BarChart3 className="h-10 w-10" />}
          title="No calculation runs for this reporting period"
          description="Execute a deterministic calculation run on verified ledger activities to generate scope, monthly, and category analytics."
        />
      )}

      {isAuthenticated && latestRun && (
        <>
          {/* Period Filter Bar & Summary */}
          <div className="grid gap-4 sm:grid-cols-3">
            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Total Deterministic CO2e</CardDescription>
                <CardTitle className="text-2xl text-primary">
                  {Number(latestRun.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Engine {latestRun.calc_engine_version} · {latestRun.rounding_policy}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Active Reporting Period</CardDescription>
                <CardTitle className="text-base">
                  <select
                    aria-label="Analytics reporting period"
                    value={selectedPeriodId}
                    onChange={(e) => setSelectedPeriodId(e.target.value)}
                    className="w-full rounded-md border bg-background px-2 py-1 text-sm font-semibold"
                  >
                    {periods.map((p) => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                </CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                {latestRun.matched_count} matched · {latestRun.missing_count} missing factors
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-1.5">
                <CardDescription>Run Completeness Status</CardDescription>
                <CardTitle className="text-lg uppercase">{latestRun.status}</CardTitle>
              </CardHeader>
              <CardContent className="text-xs text-muted-foreground">
                Completed {latestRun.completed_at ? new Date(latestRun.completed_at).toLocaleString() : 'Pending'}
              </CardContent>
            </Card>
          </div>

          {/* Charts */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Scope 1 / 2 / 3 Distribution</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                {scopeDistribution.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground">No scoped emissions.</div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={scopeDistribution} dataKey="value" nameKey="name" innerRadius={46} outerRadius={78}>
                        {scopeDistribution.map((_, idx) => (
                          <Cell key={idx} fill={SCOPE_COLORS[idx % SCOPE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip />
                    </PieChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow lg:col-span-2">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Monthly Emissions Distribution (tCO2e)</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                {monthlySeries.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground">No dated emission entries.</div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={monthlySeries}>
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                      <YAxis tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="tco2e" name="tCO2e" fill="#059669" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Activity Category + Multi-Period Comparison */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Activity-Category Breakdown</CardTitle>
              </CardHeader>
              <CardContent className="h-64">
                {categorySeries.length === 0 ? (
                  <div className="flex h-full items-center justify-center text-xs text-muted-foreground">No category breakdown available.</div>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={categorySeries} layout="vertical">
                      <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                      <XAxis type="number" tick={{ fontSize: 11 }} />
                      <YAxis dataKey="category" type="category" width={125} tick={{ fontSize: 11 }} />
                      <Tooltip />
                      <Bar dataKey="tco2e" name="tCO2e" fill="#0d9488" radius={[0, 4, 4, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                )}
              </CardContent>
            </Card>

            <Card className="cl-card-shadow">
              <CardHeader className="pb-2">
                <CardTitle className="text-base">Year-on-Year / Period Comparison</CardTitle>
                <CardDescription>Compares actual period runs without silent factor normalization</CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {periodComparison.hasMethodologyDrift && periodComparison.rows.length > 1 && (
                  <div className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>
                      Methodology comparability notice: periods use different emission factor sets/versions or contain non-completed calculation statuses.
                    </span>
                  </div>
                )}
                {periodComparison.rows.length < 2 ? (
                  <div className="flex h-48 items-center justify-center text-xs text-muted-foreground border border-dashed rounded-lg px-4 text-center">
                    <Info className="mr-2 h-4 w-4 shrink-0" />
                    Create and calculate at least two reporting periods to display year-on-year comparison.
                  </div>
                ) : (
                  <div className="h-48">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={periodComparison.rows}>
                        <CartesianGrid strokeDasharray="3 3" opacity={0.25} />
                        <XAxis dataKey="periodName" tick={{ fontSize: 11 }} />
                        <YAxis tick={{ fontSize: 11 }} />
                        <Tooltip />
                        <Bar dataKey="tco2e" name="tCO2e" fill="#047857" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>

          {/* Traceable Breakdown Table */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-2">
              <CardTitle className="text-base">Measured Activity vs. Calculated Emissions Trace</CardTitle>
            </CardHeader>
            <CardContent>
              <ResponsiveTable>
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                      <th className="py-2.5 px-3">Activity</th>
                      <th className="py-2.5 px-3">Measured Input</th>
                      <th className="py-2.5 px-3">Normalized</th>
                      <th className="py-2.5 px-3">Factor Applied</th>
                      <th className="py-2.5 px-3">Scope</th>
                      <th className="py-2.5 px-3 text-right">Deterministic tCO2e</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {filteredResults.map((r) => {
                      const meta = ledgerMap.get(r.activity_record_id)
                      return (
                        <tr key={r.id}>
                          <td className="py-2.5 px-3 font-medium">{meta?.activityType || r.factor_name || r.activity_record_id.slice(0, 8)}</td>
                          <td className="py-2.5 px-3">{meta?.rawQty || '—'} {meta?.rawUnit || ''}</td>
                          <td className="py-2.5 px-3">{r.activity_quantity || '—'} {r.activity_unit || ''}</td>
                          <td className="py-2.5 px-3">{r.factor_name || '—'} ({r.factor_version || '—'})</td>
                          <td className="py-2.5 px-3">{r.scope || '—'}</td>
                          <td className="py-2.5 px-3 text-right font-semibold">{r.emissions_t_co2e || '0'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </ResponsiveTable>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
