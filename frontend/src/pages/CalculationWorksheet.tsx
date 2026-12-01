import { useCallback, useEffect, useState } from 'react'
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  KeyRound,
  Play,
  RefreshCw,
  Shield,
  X,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken, type PaginatedResponse } from '@/lib/api'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { OrganizationItem } from '@/types/ledger'
import type {
  CalculationLogItem,
  CalculationResultItem,
  CalculationRun,
  CandidateFactor,
  EmissionFactorSet,
  ReportingPeriodItem,
} from '@/types/factorsAndCalculations'

function ResultStatusBadge({ status, isStale }: { status: string; isStale: boolean }) {
  if (isStale) {
    return <Badge variant="warning">STALE — Recalculate</Badge>
  }
  switch (status) {
    case 'CALCULATED':
      return <Badge variant="success" className="gap-1"><CheckCircle2 className="h-3 w-3" /> Calculated</Badge>
    case 'MISSING_FACTOR':
    case 'AMBIGUOUS_FACTOR':
      return <Badge variant="warning" className="gap-1"><AlertTriangle className="h-3 w-3" /> {status}</Badge>
    default:
      return <Badge variant="destructive">{status}</Badge>
  }
}

export function CalculationWorksheet() {
  const { selectedOrgId: wsOrgId, selectedPeriodId: wsPeriodId, token: wsToken, canWrite } = useWorkspace()
  const [tokenInput, setTokenInput] = useState<string>(getAuthToken() || '')
  const [authRequired, setAuthRequired] = useState<boolean>(false)
  const [organizations, setOrganizations] = useState<OrganizationItem[]>([])
  const [selectedOrgId, setSelectedOrgId] = useState<string>(wsOrgId || '')
  const [periods, setPeriods] = useState<ReportingPeriodItem[]>([])
  const [selectedPeriodId, setSelectedPeriodId] = useState<string>(wsPeriodId || '')

  useEffect(() => {
    if (wsOrgId) setSelectedOrgId(wsOrgId)
  }, [wsOrgId])

  useEffect(() => {
    if (wsPeriodId) setSelectedPeriodId(wsPeriodId)
  }, [wsPeriodId])

  useEffect(() => {
    if (wsToken !== null) {
      setTokenInput(wsToken)
      setAuthRequired(false)
    }
  }, [wsToken])
  const [factorSets, setFactorSets] = useState<EmissionFactorSet[]>([])
  const [selectedFactorSetId, setSelectedFactorSetId] = useState<string>('')

  const [runs, setRuns] = useState<CalculationRun[]>([])
  const [activeRun, setActiveRun] = useState<CalculationRun | null>(null)
  const [results, setResults] = useState<CalculationResultItem[]>([])
  const [logs, setLogs] = useState<CalculationLogItem[]>([])
  const [loading, setLoading] = useState<boolean>(true)
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  // Confirmation & Disambiguation modals
  const [confirmOpen, setConfirmOpen] = useState<boolean>(false)
  const [runningCalc, setRunningCalc] = useState<boolean>(false)

  const [resolveTarget, setResolveTarget] = useState<CalculationResultItem | null>(null)
  const [chosenFactorId, setChosenFactorId] = useState<string>('')
  const [selectionReason, setSelectionReason] = useState<string>('')
  const [showLogs, setShowLogs] = useState<boolean>(false)

  const fetchOrganizations = useCallback(async () => {
    const res = await api.get<OrganizationItem[]>('/api/organizations')
    if (res.status === 401) {
      setAuthRequired(true)
      return
    }
    if (res.data) {
      setAuthRequired(false)
      setOrganizations(res.data)
      if (!selectedOrgId && res.data.length > 0) {
        setSelectedOrgId(res.data[0].id)
      }
    }
  }, [selectedOrgId])

  const fetchContextAndRuns = useCallback(async () => {
    if (!selectedOrgId) {
      setLoading(false)
      return
    }
    setLoading(true)
    const [perRes, fsRes, runsRes] = await Promise.all([
      api.get<ReportingPeriodItem[]>(`/api/organizations/${selectedOrgId}/reporting-periods`),
      api.get<PaginatedResponse<EmissionFactorSet>>(`/api/emission-factor-sets?organization_id=${selectedOrgId}&approval_status=approved&size=50`),
      api.get<PaginatedResponse<CalculationRun>>(`/api/calculations?organization_id=${selectedOrgId}&size=25`),
    ])

    if (perRes.status === 401 || fsRes.status === 401 || runsRes.status === 401) {
      setAuthRequired(true)
      setLoading(false)
      return
    }

    setAuthRequired(false)
    if (perRes.data) setPeriods(perRes.data)
    if (fsRes.data) setFactorSets(fsRes.data.items)
    if (runsRes.data) {
      setRuns(runsRes.data.items)
      if (runsRes.data.items.length > 0) {
        const targetRun = runsRes.data.items.find((r) => r.id === activeRun?.id) || runsRes.data.items[0]
        setActiveRun(targetRun)
      } else {
        setActiveRun(null)
        setResults([])
        setLogs([])
      }
    }
    setLoading(false)
  }, [selectedOrgId, activeRun?.id])

  const fetchRunDetails = useCallback(async (runId: string) => {
    const [resResp, logsResp] = await Promise.all([
      api.get<PaginatedResponse<CalculationResultItem>>(`/api/calculations/${runId}/results?size=200`),
      api.get<CalculationLogItem[]>(`/api/calculations/${runId}/logs`),
    ])
    if (resResp.data) setResults(resResp.data.items)
    if (logsResp.data) setLogs(logsResp.data)
  }, [])

  useEffect(() => {
    fetchOrganizations()
  }, [fetchOrganizations])

  useEffect(() => {
    fetchContextAndRuns()
  }, [fetchContextAndRuns])

  useEffect(() => {
    if (activeRun?.id) {
      fetchRunDetails(activeRun.id)
    }
  }, [activeRun?.id, fetchRunDetails])

  const handleSaveToken = (e: React.FormEvent) => {
    e.preventDefault()
    setAuthToken(tokenInput)
    setAuthRequired(false)
    fetchOrganizations()
  }

  const handleConfirmRunCalculation = async () => {
    if (!selectedOrgId) return
    setRunningCalc(true)
    setBanner(null)
    const res = await api.post<CalculationRun>('/api/calculations/run', {
      organization_id: selectedOrgId,
      reporting_period_id: selectedPeriodId || null,
      factor_set_id: selectedFactorSetId || null,
    })
    setRunningCalc(false)
    setConfirmOpen(false)

    if (res.error) {
      setBanner({ type: 'error', text: res.error })
      return
    }
    if (res.data) {
      setBanner({
        type: 'success',
        text: `Calculation run completed (${res.data.status}): ${res.data.matched_count} calculated, ${res.data.missing_count} missing, ${res.data.ambiguous_count} ambiguous.`,
      })
      setActiveRun(res.data)
      fetchContextAndRuns()
      fetchRunDetails(res.data.id)
    }
  }

  const handleManualFactorSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!resolveTarget || !chosenFactorId) return
    const res = await api.post(`/api/activities/${resolveTarget.activity_record_id}/select-factor`, {
      emission_factor_id: chosenFactorId,
      reason: selectionReason.trim(),
    })
    if (res.error) {
      setBanner({ type: 'error', text: res.error })
      return
    }
    setResolveTarget(null)
    setBanner({
      type: 'success',
      text: 'Manual emission factor saved and audited. Run Calculation again to generate updated results.',
    })
    if (activeRun) fetchRunDetails(activeRun.id)
  }

  return (
    <div className="space-y-6 max-w-7xl">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Carbon Calculation Worksheet</h1>
          <p className="text-muted-foreground mt-1">
            Deterministic Python Decimal calculations from verified activity records and approved emission factors.
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={fetchContextAndRuns} disabled={loading}>
            <RefreshCw className={`h-4 w-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </Button>
          {canWrite && (
            <Button size="sm" disabled={!selectedOrgId} onClick={() => setConfirmOpen(true)}>
              <Play className="h-4 w-4 mr-1.5" />
              Run Calculation
            </Button>
          )}
        </div>
      </div>

      {/* Architectural Integrity Notice */}
      <Card className="border-amber-200 bg-amber-50/70 dark:border-amber-900 dark:bg-amber-950/30">
        <CardContent className="pt-4 pb-4 flex items-start gap-3">
          <Shield className="h-5 w-5 text-amber-700 mt-0.5 shrink-0" />
          <p className="text-xs text-amber-900 dark:text-amber-200">
            <strong>Zero Fabricated Calculations:</strong> All emission totals, formulas, and scope summaries below come
            exclusively from backend Python <code className="font-mono">Decimal</code> runs. Missing, ambiguous, expired,
            or unapproved factors are surfaced explicitly and never substituted automatically.
          </p>
        </CardContent>
      </Card>

      {authRequired && (
        <Card className="border-amber-300 bg-amber-50">
          <CardHeader className="pb-2">
            <CardTitle className="text-base flex items-center gap-2 text-amber-900">
              <KeyRound className="h-4 w-4" />
              Authentication Required
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveToken} className="flex gap-2">
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste Bearer JWT token..."
                className="flex-1 rounded-md border bg-background px-3 py-2 text-sm"
              />
              <Button type="submit" size="sm">Connect</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {banner && (
        <div
          className={`flex items-center justify-between rounded-md border px-4 py-3 text-sm ${
            banner.type === 'success' ? 'border-green-300 bg-green-50 text-green-900' : 'border-red-300 bg-red-50 text-red-900'
          }`}
        >
          <span>{banner.text}</span>
          <button onClick={() => setBanner(null)}><X className="h-4 w-4" /></button>
        </div>
      )}

      {/* Parameters & Run Selector */}
      <Card>
        <CardContent className="pt-4 pb-4 grid grid-cols-1 md:grid-cols-4 gap-3">
          <div>
            <label className="text-xs font-medium block mb-1">Organization</label>
            <select
              value={selectedOrgId}
              onChange={(e) => setSelectedOrgId(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">Select organization...</option>
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>{org.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-medium block mb-1">Reporting Period (Optional)</label>
            <select
              value={selectedPeriodId}
              onChange={(e) => setSelectedPeriodId(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">All Periods</option>
              {periods.map((p) => (
                <option key={p.id} value={p.id}>{p.name} ({p.start_date})</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-medium block mb-1">Pinned Factor Set (Optional)</label>
            <select
              value={selectedFactorSetId}
              onChange={(e) => setSelectedFactorSetId(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">Any Approved Factor Set</option>
              {factorSets.map((fs) => (
                <option key={fs.id} value={fs.id}>{fs.set_name} (v{fs.version})</option>
              ))}
            </select>
          </div>
          <div>
            <label className="text-xs font-medium block mb-1">Historical Calculation Run</label>
            <select
              value={activeRun?.id || ''}
              onChange={(e) => {
                const found = runs.find((r) => r.id === e.target.value) || null
                setActiveRun(found)
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {runs.length === 0 ? (
                <option value="">No calculation runs yet</option>
              ) : runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {new Date(r.created_at).toLocaleString()} · {r.status}
                </option>
              ))}
            </select>
          </div>
        </CardContent>
      </Card>

      {/* Run Summary KPIs */}
      {activeRun && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Total Emissions</p>
              <p className="text-xl font-bold font-mono text-emerald-700 mt-1">
                {activeRun.total_emissions_kg_co2e} <span className="text-xs font-normal">kg CO₂e</span>
              </p>
              <p className="text-[11px] font-mono text-muted-foreground">{activeRun.total_emissions_t_co2e} tCO₂e</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Scope 1 / Scope 2</p>
              <p className="text-xs font-mono mt-1">S1: {activeRun.scope1_kg_co2e} kg</p>
              <p className="text-xs font-mono">S2: {activeRun.scope2_kg_co2e} kg</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Matched / Calculated</p>
              <p className="text-2xl font-bold text-green-600 mt-1">{activeRun.matched_count}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Missing / Ambiguous</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">
                {activeRun.missing_count} / {activeRun.ambiguous_count}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Run Status</p>
              <div className="mt-1.5">
                <Badge variant={activeRun.status === 'completed' ? 'success' : activeRun.status === 'stale' ? 'warning' : 'secondary'}>
                  {activeRun.status}
                </Badge>
              </div>
              <p className="text-[10px] text-muted-foreground mt-1">{activeRun.calc_engine_version}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Worksheet Table */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-lg flex items-center gap-2">
              <Calculator className="h-5 w-5 text-primary" />
              Calculation Worksheet Rows
            </CardTitle>
            <CardDescription>Line-by-line deterministic arithmetic and factor provenance.</CardDescription>
          </div>
          {activeRun && (
            <Button variant="outline" size="sm" onClick={() => setShowLogs((s) => !s)}>
              {showLogs ? 'Hide Execution Logs' : `View Logs (${logs.length})`}
            </Button>
          )}
        </CardHeader>
        <CardContent className="p-0">
          {!activeRun ? (
            <div className="p-10 text-center text-sm text-muted-foreground">
              Select an organization and click <strong>Run Calculation</strong> to compute emissions from verified activities.
            </div>
          ) : results.length === 0 ? (
            <div className="p-8 text-center text-sm text-muted-foreground">No calculation result rows in this run.</div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="border-b bg-muted/40 text-muted-foreground uppercase">
                  <tr>
                    <th className="px-3 py-2.5 text-left">Activity</th>
                    <th className="px-3 py-2.5 text-left">Original Qty</th>
                    <th className="px-3 py-2.5 text-left">Normalized Qty</th>
                    <th className="px-3 py-2.5 text-left">Scope</th>
                    <th className="px-3 py-2.5 text-left">Selected Factor &amp; Version</th>
                    <th className="px-3 py-2.5 text-left">Formula</th>
                    <th className="px-3 py-2.5 text-left">Calculated Emissions</th>
                    <th className="px-3 py-2.5 text-left">Status &amp; Warnings</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {results.map((r) => (
                    <tr key={r.id} className="hover:bg-muted/20 align-top">
                      <td className="px-3 py-2.5 space-y-0.5">
                        <div className="font-semibold capitalize">{(r.activity_type || 'activity').replace(/_/g, ' ')}</div>
                        <div className="text-muted-foreground">{r.activity_description || r.activity_record_id.slice(0, 8)}</div>
                        {r.source_locator && <code className="text-[10px] text-primary">{r.source_locator}</code>}
                      </td>
                      <td className="px-3 py-2.5 font-mono">
                        {r.original_quantity ? `${r.original_quantity} ${r.original_unit || ''}` : '—'}
                      </td>
                      <td className="px-3 py-2.5 font-mono font-medium">
                        {r.activity_quantity ? `${r.activity_quantity} ${r.activity_unit || ''}` : '—'}
                      </td>
                      <td className="px-3 py-2.5">{r.scope ? `Scope ${r.scope}` : '—'}</td>
                      <td className="px-3 py-2.5 space-y-0.5">
                        {r.factor_name ? (
                          <>
                            <div className="font-medium">{r.factor_name}</div>
                            <div className="font-mono text-[11px]">{r.emission_factor_value} {r.emission_factor_unit}</div>
                            <div className="text-muted-foreground">{r.factor_source} · v{r.factor_version}</div>
                          </>
                        ) : (
                          <span className="text-muted-foreground">No factor matched</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] max-w-xs break-words">
                        {r.formula || '—'}
                      </td>
                      <td className="px-3 py-2.5 font-mono">
                        {r.rounded_emissions ? (
                          <div>
                            <div className="font-bold text-emerald-700">{r.rounded_emissions} {r.result_unit}</div>
                            <div className="text-[10px] text-muted-foreground">Exact: {r.unrounded_emissions}</div>
                          </div>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 space-y-1.5 max-w-xs">
                        <ResultStatusBadge status={r.calculation_status} isStale={r.is_stale} />
                        {r.stale_reason && <div className="text-[11px] text-amber-700">{r.stale_reason}</div>}
                        {r.warnings && r.warnings.length > 0 && (
                          <ul className="list-disc pl-4 text-[11px] text-amber-800 space-y-0.5">
                            {r.warnings.map((w, i) => <li key={i}>{w}</li>)}
                          </ul>
                        )}
                        {r.calculation_status === 'AMBIGUOUS_FACTOR' && r.candidate_factor_ids && r.candidate_factor_ids.length > 0 && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              setResolveTarget(r)
                              setChosenFactorId(r.candidate_factor_ids?.[0]?.id || '')
                              setSelectionReason('')
                            }}
                          >
                            Select Factor ({r.candidate_factor_ids.length})
                          </Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Execution Logs Panel */}
      {showLogs && activeRun && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Calculation Matching &amp; Formula Logs</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 max-h-72 overflow-y-auto text-xs font-mono">
            {logs.map((log) => (
              <div key={log.id} className="border-b pb-1.5">
                <span className="font-semibold">[{log.level}] [{log.match_outcome}]</span> {log.message}
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Confirmation Modal */}
      {confirmOpen && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-md">
            <CardHeader>
              <CardTitle className="text-lg">Confirm Calculation Run</CardTitle>
              <CardDescription>
                Executes deterministic Python Decimal calculations on verified activity records using approved factors.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
              <div className="rounded border p-3 bg-muted/20 text-xs space-y-1">
                <p><strong>Organization:</strong> {organizations.find((o) => o.id === selectedOrgId)?.name}</p>
                <p><strong>Period:</strong> {periods.find((p) => p.id === selectedPeriodId)?.name || 'All reporting periods'}</p>
                <p><strong>Factor Set:</strong> {factorSets.find((f) => f.id === selectedFactorSetId)?.set_name || 'Auto-match across approved sets'}</p>
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setConfirmOpen(false)}>Cancel</Button>
                <Button disabled={runningCalc} onClick={handleConfirmRunCalculation}>
                  {runningCalc ? 'Running...' : 'Confirm & Execute'}
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Ambiguous Factor Disambiguation Modal */}
      {resolveTarget && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-lg">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-lg">Disambiguate Emission Factor</CardTitle>
                <CardDescription>Multiple approved factors matched. Select the authoritative factor with an audit reason.</CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setResolveTarget(null)}><X className="h-4 w-4" /></Button>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleManualFactorSubmit} className="space-y-4 text-xs">
                <div className="space-y-2">
                  {(resolveTarget.candidate_factor_ids || []).map((cand: CandidateFactor) => (
                    <label key={cand.id} className="flex items-start gap-2 border rounded p-2.5 cursor-pointer hover:bg-muted/30">
                      <input
                        type="radio"
                        name="candidateFactor"
                        value={cand.id}
                        checked={chosenFactorId === cand.id}
                        onChange={() => setChosenFactorId(cand.id)}
                        className="mt-1"
                      />
                      <div>
                        <div className="font-semibold">{cand.factor_name} ({cand.factor_id})</div>
                        <div className="font-mono">{cand.factor_value} {cand.factor_unit} · Scope {cand.scope}</div>
                        <div className="text-muted-foreground">{cand.source_name} v{cand.version} · {cand.geography} ({cand.applicable_year})</div>
                      </div>
                    </label>
                  ))}
                </div>
                <div>
                  <label className="font-medium block mb-1">Mandatory Audit Reason *</label>
                  <textarea
                    required
                    minLength={3}
                    rows={2}
                    value={selectionReason}
                    onChange={(e) => setSelectionReason(e.target.value)}
                    placeholder="Explain why this emission factor is selected..."
                    className="w-full rounded-md border bg-background px-3 py-2 text-xs"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <Button type="button" variant="outline" onClick={() => setResolveTarget(null)}>Cancel</Button>
                  <Button type="submit" disabled={!chosenFactorId || selectionReason.trim().length < 3}>Save Selection</Button>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
