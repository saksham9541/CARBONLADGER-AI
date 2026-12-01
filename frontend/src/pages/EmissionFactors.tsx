import { useCallback, useEffect, useState } from 'react'
import {
  Archive,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  FlaskConical,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken, type PaginatedResponse } from '@/lib/api'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { OrganizationItem } from '@/types/ledger'
import type {
  EmissionFactor,
  EmissionFactorSet,
  EmissionFactorSetDetail,
  FactorPreview,
} from '@/types/factorsAndCalculations'

const CANONICAL_MAPPING_FIELDS = [
  { key: 'factor_id', label: 'Factor ID *' },
  { key: 'factor_name', label: 'Factor Name *' },
  { key: 'activity_type', label: 'Activity Type *' },
  { key: 'factor_value', label: 'Factor Value *' },
  { key: 'factor_unit', label: 'Factor Unit *' },
  { key: 'scope', label: 'Scope *' },
  { key: 'activity_unit', label: 'Activity Unit' },
  { key: 'geography', label: 'Geography' },
  { key: 'applicable_year', label: 'Applicable Year' },
  { key: 'effective_from', label: 'Effective From' },
  { key: 'effective_to', label: 'Effective To' },
  { key: 'source_name', label: 'Source Name' },
  { key: 'source_reference', label: 'Source Reference' },
  { key: 'methodology', label: 'Methodology' },
]

function FactorStatusBadge({ status }: { status: string }) {
  switch (status) {
    case 'approved':
      return <Badge variant="success" className="gap-1"><Lock className="h-3 w-3" /> Approved</Badge>
    case 'validated':
      return <Badge variant="default">Validated</Badge>
    case 'archived':
      return <Badge variant="secondary">Archived</Badge>
    default:
      return <Badge variant="warning">Draft</Badge>
  }
}

export function EmissionFactors() {
  const { selectedOrgId: wsOrgId, token: wsToken, canWrite, isAdmin } = useWorkspace()
  const [tokenInput, setTokenInput] = useState<string>(getAuthToken() || '')
  const [authRequired, setAuthRequired] = useState<boolean>(false)
  const [organizations, setOrganizations] = useState<OrganizationItem[]>([])
  const [selectedOrgId, setSelectedOrgId] = useState<string>(wsOrgId || '')

  useEffect(() => {
    if (wsOrgId) setSelectedOrgId(wsOrgId)
  }, [wsOrgId])

  useEffect(() => {
    if (wsToken !== null) {
      setTokenInput(wsToken)
      setAuthRequired(false)
    }
  }, [wsToken])

  // Factor Sets & Factors List
  const [factorSets, setFactorSets] = useState<EmissionFactorSet[]>([])
  const [selectedSetDetail, setSelectedSetDetail] = useState<EmissionFactorSetDetail | null>(null)
  const [factors, setFactors] = useState<PaginatedResponse<EmissionFactor> | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [banner, setBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  // Search & Filter
  const [search, setSearch] = useState<string>('')
  const [scopeFilter, setScopeFilter] = useState<string>('')
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [setFilter, setSetFilter] = useState<string>('')
  const [page, setPage] = useState<number>(1)

  // Upload & Mapping State
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [previewData, setPreviewData] = useState<FactorPreview | null>(null)
  const [columnMapping, setColumnMapping] = useState<Record<string, string>>({})
  const [setName, setSetName] = useState<string>('')
  const [sourceName, setSourceName] = useState<string>('')
  const [version, setVersion] = useState<string>('1.0')
  const [applicableYear, setApplicableYear] = useState<string>('2026')
  const [geography, setGeography] = useState<string>('IN')
  const [effectiveFrom, setEffectiveFrom] = useState<string>('')
  const [effectiveTo, setEffectiveTo] = useState<string>('')
  const [sourceRef, setSourceRef] = useState<string>('')
  const [uploading, setUploading] = useState<boolean>(false)
  const [validationErrors, setValidationErrors] = useState<string | null>(null)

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

  const fetchRegistryData = useCallback(async () => {
    setLoading(true)
    const setParams = new URLSearchParams({ page: '1', size: '50' })
    if (selectedOrgId) setParams.set('organization_id', selectedOrgId)

    const factorParams = new URLSearchParams({ page: String(page), size: '15' })
    if (selectedOrgId) factorParams.set('organization_id', selectedOrgId)
    if (search.trim()) factorParams.set('search', search.trim())
    if (scopeFilter) factorParams.set('scope', scopeFilter)
    if (statusFilter) factorParams.set('approval_status', statusFilter)
    if (setFilter) factorParams.set('factor_set_id', setFilter)

    const [setsRes, factorsRes] = await Promise.all([
      api.get<PaginatedResponse<EmissionFactorSet>>(`/api/emission-factor-sets?${setParams.toString()}`),
      api.get<PaginatedResponse<EmissionFactor>>(`/api/emission-factors?${factorParams.toString()}`),
    ])

    if (setsRes.status === 401 || factorsRes.status === 401) {
      setAuthRequired(true)
      setLoading(false)
      return
    }

    setAuthRequired(false)
    if (setsRes.data) setFactorSets(setsRes.data.items)
    if (factorsRes.data) setFactors(factorsRes.data)
    setLoading(false)
  }, [selectedOrgId, page, search, scopeFilter, statusFilter, setFilter])

  useEffect(() => {
    fetchOrganizations()
  }, [fetchOrganizations])

  useEffect(() => {
    fetchRegistryData()
  }, [fetchRegistryData])

  const handleSaveToken = (e: React.FormEvent) => {
    e.preventDefault()
    setAuthToken(tokenInput)
    setAuthRequired(false)
    fetchOrganizations()
    fetchRegistryData()
  }

  const handlePreviewFile = async () => {
    if (!uploadFile) return
    setValidationErrors(null)
    setBanner(null)
    const fd = new FormData()
    fd.append('file', uploadFile)
    const res = await api.upload<FactorPreview>('/api/emission-factors/preview', fd)
    if (res.error) {
      setValidationErrors(res.error)
      return
    }
    if (res.data) {
      setPreviewData(res.data)
      const initialMap: Record<string, string> = {}
      Object.entries(res.data.suggested_mapping).forEach(([k, v]) => {
        if (v) initialMap[k] = v
      })
      setColumnMapping(initialMap)
      if (!setName) {
        setSetName(uploadFile.name.replace(/\.(csv|xlsx)$/i, ''))
      }
    }
  }

  const handleUploadFactorSet = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!uploadFile || !selectedOrgId) {
      setValidationErrors('Select an organization and a CSV/XLSX file first.')
      return
    }
    setUploading(true)
    setValidationErrors(null)
    setBanner(null)

    const fd = new FormData()
    fd.append('file', uploadFile)
    fd.append('organization_id', selectedOrgId)
    fd.append('set_name', setName.trim())
    fd.append('source_name', sourceName.trim())
    fd.append('version', version.trim())
    fd.append('applicable_year', applicableYear.trim())
    fd.append('geography', geography.trim())
    if (effectiveFrom) fd.append('effective_from', effectiveFrom)
    if (effectiveTo) fd.append('effective_to', effectiveTo)
    if (sourceRef.trim()) fd.append('source_reference', sourceRef.trim())
    if (Object.keys(columnMapping).length > 0) {
      fd.append('column_mapping_json', JSON.stringify(columnMapping))
    }

    const res = await api.upload<EmissionFactorSetDetail>('/api/emission-factors/upload', fd)
    setUploading(false)

    if (res.error) {
      setValidationErrors(res.error)
      return
    }

    setBanner({
      type: 'success',
      text: `Uploaded draft factor set '${res.data?.factor_set.set_name}' v${res.data?.factor_set.version} with ${res.data?.factors.length || 0} validated factors.`,
    })
    setUploadFile(null)
    setPreviewData(null)
    fetchRegistryData()
  }

  const openSetDetail = async (setId: string) => {
    const res = await api.get<EmissionFactorSetDetail>(`/api/emission-factor-sets/${setId}`)
    if (res.data) {
      setSelectedSetDetail(res.data)
    }
  }

  const handleSetLifecycleAction = async (setId: string, action: 'validate' | 'approve' | 'archive') => {
    setBanner(null)
    const body = action === 'validate' ? undefined : { comments: `Executed via Emission Factors UI (${action})` }
    const res = await api.post<EmissionFactorSet>(`/api/emission-factor-sets/${setId}/${action}`, body)
    if (res.error) {
      setBanner({ type: 'error', text: res.error })
      return
    }
    setBanner({ type: 'success', text: `Factor set updated to status '${res.data?.approval_status}'.` })
    fetchRegistryData()
    if (selectedSetDetail?.factor_set.id === setId) {
      openSetDetail(setId)
    }
  }

  return (
    <div className="space-y-6 max-w-7xl">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Emission Factor Registry</h1>
          <p className="text-muted-foreground mt-1">
            Upload versioned CSV/XLSX emission factors, map columns, validate units, and govern formal approvals.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={fetchRegistryData} disabled={loading}>
          <RefreshCw className={`h-4 w-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
          Refresh Registry
        </Button>
      </div>

      {/* Governance Rule Banner */}
      <Card className="border-emerald-200 bg-emerald-50/70 dark:border-emerald-900 dark:bg-emerald-950/30">
        <CardContent className="pt-4 pb-4 flex items-start gap-3">
          <ShieldCheck className="h-5 w-5 text-emerald-700 dark:text-emerald-400 mt-0.5 shrink-0" />
          <p className="text-xs text-emerald-900 dark:text-emerald-200">
            <strong>Version Immutability:</strong> Approved emission factor sets are locked permanently and cannot be edited.
            To update any factor value, upload a new version. Historical calculations always retain the exact factor ID and version used.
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

      {/* Upload & Mapping Card */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg flex items-center gap-2">
            <Upload className="h-5 w-5 text-primary" />
            Upload Versioned Factor Spreadsheet (CSV / XLSX)
          </CardTitle>
          <CardDescription>
            Preview spreadsheet rows, verify column mappings, and submit as a draft factor set.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={handleUploadFactorSet} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <label className="text-xs font-medium block mb-1">Organization *</label>
                <select
                  required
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
                <label className="text-xs font-medium block mb-1">CSV / XLSX File *</label>
                <div className="flex gap-2">
                  <input
                    type="file"
                    accept=".csv,.xlsx"
                    onChange={(e) => {
                      setUploadFile(e.target.files?.[0] || null)
                      setPreviewData(null)
                      setValidationErrors(null)
                    }}
                    className="w-full text-xs border rounded-md p-1.5 bg-background"
                  />
                  <Button type="button" variant="outline" size="sm" disabled={!uploadFile} onClick={handlePreviewFile}>
                    Preview
                  </Button>
                </div>
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Factor Set Name *</label>
                <input
                  required
                  value={setName}
                  onChange={(e) => setSetName(e.target.value)}
                  placeholder="e.g. India Grid & Fuel Factors 2026"
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
              <div>
                <label className="text-xs font-medium block mb-1">Source Name *</label>
                <input required value={sourceName} onChange={(e) => setSourceName(e.target.value)} placeholder="CEA / DESNZ" className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Version *</label>
                <input required value={version} onChange={(e) => setVersion(e.target.value)} placeholder="22.0" className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Year *</label>
                <input required type="number" value={applicableYear} onChange={(e) => setApplicableYear(e.target.value)} className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Geography *</label>
                <input required value={geography} onChange={(e) => setGeography(e.target.value)} placeholder="IN" className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Effective From</label>
                <input type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="text-xs font-medium block mb-1">Effective To</label>
                <input type="date" value={effectiveTo} onChange={(e) => setEffectiveTo(e.target.value)} className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
              </div>
            </div>

            <div>
              <label className="text-xs font-medium block mb-1">Source Reference (Optional)</label>
              <input value={sourceRef} onChange={(e) => setSourceRef(e.target.value)} placeholder="e.g. Table 4.2, Baseline Grid Database v22.0" className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
            </div>

            {previewData && (
              <div className="rounded-md border p-4 bg-muted/20 space-y-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <FileSpreadsheet className="h-4 w-4 text-primary" />
                    Preview: {previewData.file_name} ({previewData.total_rows} rows)
                  </div>
                  <code className="text-[11px] text-muted-foreground">SHA-256: {previewData.file_hash.slice(0, 16)}...</code>
                </div>

                {/* Column Mapper */}
                <div>
                  <p className="text-xs font-semibold mb-2">Spreadsheet Column Mapping</p>
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                    {CANONICAL_MAPPING_FIELDS.map((field) => (
                      <div key={field.key}>
                        <label className="text-[11px] text-muted-foreground block mb-0.5">{field.label}</label>
                        <select
                          value={columnMapping[field.key] || ''}
                          onChange={(e) => setColumnMapping((m) => ({ ...m, [field.key]: e.target.value }))}
                          className="w-full rounded border bg-background px-2 py-1 text-xs"
                        >
                          <option value="">(Not mapped)</option>
                          {previewData.headers.map((h) => (
                            <option key={h} value={h}>{h}</option>
                          ))}
                        </select>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Sample Rows */}
                <div className="overflow-x-auto max-h-48 border rounded">
                  <table className="w-full text-xs">
                    <thead className="bg-muted text-left">
                      <tr>
                        {previewData.headers.map((h) => (
                          <th key={h} className="px-2 py-1.5 font-medium">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {previewData.sample_rows.slice(0, 5).map((row, idx) => (
                        <tr key={idx}>
                          {previewData.headers.map((h) => (
                            <td key={h} className="px-2 py-1 whitespace-nowrap">
                              {String(row[h] ?? '')}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {validationErrors && (
              <div className="rounded-md border border-red-300 bg-red-50 p-3 text-xs text-red-800 whitespace-pre-wrap">
                {validationErrors}
              </div>
            )}

            <div className="flex justify-end">
              <Button type="submit" disabled={!uploadFile || uploading}>
                {uploading ? 'Validating & Uploading...' : 'Upload Draft Factor Set'}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Factor Sets Versioning Table */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Versioned Emission Factor Sets</CardTitle>
          <CardDescription>Review lifecycle status, validate drafts, approve immutable versions, or archive old sets.</CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {factorSets.length === 0 ? (
            <div className="p-8 text-center text-sm text-muted-foreground">
              No emission factor sets uploaded yet.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-muted/40 text-xs text-muted-foreground uppercase">
                  <tr>
                    <th className="px-4 py-2.5 text-left">Set Name &amp; Source</th>
                    <th className="px-4 py-2.5 text-left">Version</th>
                    <th className="px-4 py-2.5 text-left">Scope / Geo / Year</th>
                    <th className="px-4 py-2.5 text-left">Factors</th>
                    <th className="px-4 py-2.5 text-left">Status</th>
                    <th className="px-4 py-2.5 text-right">Governance Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {factorSets.map((fs) => (
                    <tr key={fs.id} className="hover:bg-muted/20">
                      <td className="px-4 py-3">
                        <button onClick={() => openSetDetail(fs.id)} className="font-medium text-left hover:underline text-primary">
                          {fs.set_name}
                        </button>
                        <div className="text-xs text-muted-foreground">{fs.source_name} · {fs.file_name}</div>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">v{fs.version}</td>
                      <td className="px-4 py-3 text-xs">
                        {fs.ownership_scope} · {fs.geography} · {fs.applicable_year}
                      </td>
                      <td className="px-4 py-3 text-xs">{fs.factor_count}</td>
                      <td className="px-4 py-3"><FactorStatusBadge status={fs.approval_status} /></td>
                      <td className="px-4 py-3 text-right space-x-1 whitespace-nowrap">
                        {canWrite && fs.approval_status === 'draft' && (
                          <Button size="sm" variant="outline" onClick={() => handleSetLifecycleAction(fs.id, 'validate')}>
                            Validate
                          </Button>
                        )}
                        {isAdmin && (fs.approval_status === 'draft' || fs.approval_status === 'validated') && (
                          <Button size="sm" onClick={() => handleSetLifecycleAction(fs.id, 'approve')}>
                            <CheckCircle2 className="h-3.5 w-3.5 mr-1" /> Approve
                          </Button>
                        )}
                        {isAdmin && fs.approval_status !== 'archived' && (
                          <Button size="sm" variant="secondary" onClick={() => handleSetLifecycleAction(fs.id, 'archive')}>
                            <Archive className="h-3.5 w-3.5 mr-1" /> Archive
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

      {/* Search & Filter Individual Factors */}
      <Card>
        <CardHeader>
          <CardTitle className="text-lg flex items-center gap-2">
            <FlaskConical className="h-5 w-5 text-primary" />
            Emission Factors Directory
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <div className="relative">
              <Search className="h-4 w-4 absolute left-3 top-2.5 text-muted-foreground" />
              <input
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1) }}
                placeholder="Search code, name, activity..."
                className="w-full rounded-md border bg-background pl-9 pr-3 py-2 text-sm"
              />
            </div>
            <select value={scopeFilter} onChange={(e) => { setScopeFilter(e.target.value); setPage(1) }} className="rounded-md border bg-background px-3 py-2 text-sm">
              <option value="">All Scopes</option>
              <option value="1">Scope 1</option>
              <option value="2">Scope 2</option>
              <option value="3">Scope 3</option>
            </select>
            <select value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1) }} className="rounded-md border bg-background px-3 py-2 text-sm">
              <option value="">All Statuses</option>
              <option value="approved">Approved</option>
              <option value="validated">Validated</option>
              <option value="draft">Draft</option>
              <option value="archived">Archived</option>
            </select>
            <select value={setFilter} onChange={(e) => { setSetFilter(e.target.value); setPage(1) }} className="rounded-md border bg-background px-3 py-2 text-sm">
              <option value="">All Factor Sets</option>
              {factorSets.map((fs) => (
                <option key={fs.id} value={fs.id}>{fs.set_name} (v{fs.version})</option>
              ))}
            </select>
          </div>

          <div className="overflow-x-auto border rounded-md">
            <table className="w-full text-sm">
              <thead className="border-b bg-muted/40 text-xs text-muted-foreground uppercase">
                <tr>
                  <th className="px-3 py-2.5 text-left">Factor ID &amp; Name</th>
                  <th className="px-3 py-2.5 text-left">Activity &amp; Scope</th>
                  <th className="px-3 py-2.5 text-left">Factor Value</th>
                  <th className="px-3 py-2.5 text-left">Geo / Year</th>
                  <th className="px-3 py-2.5 text-left">Source &amp; Version</th>
                  <th className="px-3 py-2.5 text-left">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {!factors || factors.items.length === 0 ? (
                  <tr><td colSpan={6} className="p-6 text-center text-muted-foreground">No matching factors found.</td></tr>
                ) : factors.items.map((f) => (
                  <tr key={f.id} className="hover:bg-muted/20">
                    <td className="px-3 py-2.5">
                      <div className="font-mono text-xs font-semibold">{f.factor_id}</div>
                      <div className="text-xs">{f.factor_name}</div>
                    </td>
                    <td className="px-3 py-2.5 text-xs">
                      <div className="capitalize">{f.activity_type}</div>
                      <span className="text-muted-foreground">Scope {f.scope}</span>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-xs font-semibold">
                      {f.factor_value} {f.factor_unit}
                    </td>
                    <td className="px-3 py-2.5 text-xs">{f.geography} · {f.applicable_year}</td>
                    <td className="px-3 py-2.5 text-xs">
                      <div>{f.source_name} v{f.version}</div>
                      <div className="text-[11px] text-muted-foreground">{f.source_reference || '—'}</div>
                    </td>
                    <td className="px-3 py-2.5"><FactorStatusBadge status={f.approval_status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {factors && factors.pages > 1 && (
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>Page {factors.page} of {factors.pages} ({factors.total} factors)</span>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}><ChevronLeft className="h-4 w-4" /></Button>
                <Button size="sm" variant="outline" disabled={page >= factors.pages} onClick={() => setPage((p) => p + 1)}><ChevronRight className="h-4 w-4" /></Button>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Factor Set Detail Modal */}
      {selectedSetDetail && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-2xl max-h-[85vh] overflow-y-auto">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-lg">{selectedSetDetail.factor_set.set_name}</CardTitle>
                <CardDescription>
                  {selectedSetDetail.factor_set.source_name} v{selectedSetDetail.factor_set.version} · {selectedSetDetail.factor_set.geography} ({selectedSetDetail.factor_set.applicable_year})
                </CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setSelectedSetDetail(null)}><X className="h-4 w-4" /></Button>
            </CardHeader>
            <CardContent className="space-y-4 text-xs">
              <div className="rounded border p-3 bg-muted/20">
                <p><strong>Status:</strong> {selectedSetDetail.factor_set.approval_status}</p>
                <p><strong>File SHA-256:</strong> <code className="font-mono">{selectedSetDetail.factor_set.file_hash}</code></p>
              </div>
              <div>
                <p className="font-semibold mb-1">Governance &amp; Approval Audit History</p>
                {selectedSetDetail.approvals.length === 0 ? (
                  <p className="text-muted-foreground">No lifecycle approval actions recorded yet.</p>
                ) : selectedSetDetail.approvals.map((ap) => (
                  <div key={ap.id} className="border rounded p-2 mb-1.5">
                    <span className="font-semibold uppercase">{ap.action}</span> by {ap.approved_by_email || ap.approved_by} on {new Date(ap.approved_at).toLocaleString()}
                    {ap.comments && <p className="text-muted-foreground mt-0.5">{ap.comments}</p>}
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
