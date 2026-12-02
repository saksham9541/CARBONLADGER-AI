import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  Edit3,
  ExternalLink,
  FileSearch,
  History,
  KeyRound,
  Lock,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react'
import { api, getAuthToken, setAuthToken } from '@/lib/api'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type {
  ActivityLedgerItem,
  ActivityRevision,
  ActivitySourceProvenance,
  LedgerResponse,
  OrganizationItem,
} from '@/types/ledger'

function formatDisplayNumber(val?: string | null): string {
  if (val === null || val === undefined || val === '') return '—'
  if (val.includes('.')) {
    return val.replace(/\.?0+$/, '') || '0'
  }
  return val
}

function VerificationBadge({ status }: { status: string }) {
  switch (status) {
    case 'verified':
      return <Badge variant="success" className="gap-1"><CheckCircle2 className="h-3 w-3" /> Verified</Badge>
    case 'needs_review':
      return <Badge variant="warning" className="gap-1"><AlertTriangle className="h-3 w-3" /> Needs Review</Badge>
    case 'rejected':
      return <Badge variant="destructive">Rejected</Badge>
    default:
      return <Badge variant="secondary">Unverified</Badge>
  }
}

export function SourceLedger() {
  const { selectedOrgId: wsOrgId, selectedPeriodId: wsPeriodId, token: wsToken, canWrite } = useWorkspace()

  // Auth / Tenant Selection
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

  // Filters & Pagination
  const [searchParams] = useSearchParams()
  const [search, setSearch] = useState<string>(() => searchParams.get('search') || '')
  const [activityTypeFilter, setActivityTypeFilter] = useState<string>(() => searchParams.get('activity_type') || '')
  const [verificationFilter, setVerificationFilter] = useState<string>('')
  const [duplicateOnly, setDuplicateOnly] = useState<boolean>(false)
  const [sortBy, setSortBy] = useState<string>('created_at')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [page, setPage] = useState<number>(1)
  const pageSize = 15

  // Data State
  const [ledger, setLedger] = useState<LedgerResponse | null>(null)
  const [loading, setLoading] = useState<boolean>(true)
  const [error, setError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  // Modal / Drawer State
  const [sourceModalItem, setSourceModalItem] = useState<ActivityLedgerItem | null>(null)
  const [sourceDetail, setSourceDetail] = useState<ActivitySourceProvenance | null>(null)
  const [sourceLoading, setSourceLoading] = useState<boolean>(false)

  const [historyModalItem, setHistoryModalItem] = useState<ActivityLedgerItem | null>(null)
  const [revisions, setRevisions] = useState<ActivityRevision[]>([])
  const [historyLoading, setHistoryLoading] = useState<boolean>(false)

  const [editModalItem, setEditModalItem] = useState<ActivityLedgerItem | null>(null)
  const [editQuantity, setEditQuantity] = useState<string>('')
  const [editUnit, setEditUnit] = useState<string>('')
  const [editInvoiceNumber, setEditInvoiceNumber] = useState<string>('')
  const [editSupplier, setEditSupplier] = useState<string>('')
  const [editReason, setEditReason] = useState<string>('')
  const [editDuplicateReview, setEditDuplicateReview] = useState<string>('')
  const [submittingEdit, setSubmittingEdit] = useState<boolean>(false)

  const [verifyingId, setVerifyingId] = useState<string | null>(null)

  const fetchOrganizations = useCallback(async () => {
    const res = await api.get<OrganizationItem[]>('/api/organizations')
    if (res.status === 401) {
      setAuthRequired(true)
      return
    }
    if (res.data) {
      setAuthRequired(false)
      setOrganizations(res.data)
    }
  }, [])

  const fetchLedger = useCallback(async () => {
    setLoading(true)
    setError(null)

    const params = new URLSearchParams()
    params.set('page', String(page))
    params.set('size', String(pageSize))
    params.set('sort_by', sortBy)
    params.set('sort_order', sortOrder)
    if (selectedOrgId) params.set('organization_id', selectedOrgId)
    if (wsPeriodId) params.set('reporting_period_id', wsPeriodId)
    if (search.trim()) params.set('search', search.trim())
    if (activityTypeFilter) params.set('activity_type', activityTypeFilter)
    if (verificationFilter) params.set('verification_status', verificationFilter)
    if (duplicateOnly) params.set('has_duplicate_warning', 'true')

    const res = await api.get<LedgerResponse>(`/api/ledger?${params.toString()}`)
    if (res.status === 401) {
      setAuthRequired(true)
      setLoading(false)
      return
    }
    if (res.error) {
      setError(res.error)
      setLoading(false)
      return
    }

    setAuthRequired(false)
    setLedger(res.data || null)
    setLoading(false)
  }, [page, sortBy, sortOrder, selectedOrgId, wsPeriodId, search, activityTypeFilter, verificationFilter, duplicateOnly])

  useEffect(() => {
    fetchOrganizations()
  }, [fetchOrganizations])

  useEffect(() => {
    fetchLedger()
  }, [fetchLedger])

  const handleSaveToken = (e: React.FormEvent) => {
    e.preventDefault()
    setAuthToken(tokenInput)
    setAuthRequired(false)
    fetchOrganizations()
    fetchLedger()
  }

  const openSourceInspector = async (item: ActivityLedgerItem) => {
    setSourceModalItem(item)
    setSourceDetail(null)
    setSourceLoading(true)
    const res = await api.get<ActivitySourceProvenance>(`/api/activities/${item.id}/source`)
    if (res.data) {
      setSourceDetail(res.data)
    } else if (res.error) {
      setActionMessage({ type: 'error', text: res.error })
    }
    setSourceLoading(false)
  }

  const openHistoryDrawer = async (item: ActivityLedgerItem) => {
    setHistoryModalItem(item)
    setRevisions([])
    setHistoryLoading(true)
    const res = await api.get<ActivityRevision[]>(`/api/activities/${item.id}/history`)
    if (res.data) {
      setRevisions(res.data)
    }
    setHistoryLoading(false)
  }

  const openCorrectionModal = (item: ActivityLedgerItem) => {
    setEditModalItem(item)
    setEditQuantity(formatDisplayNumber(item.effective_quantity))
    setEditUnit(item.effective_unit || '')
    setEditInvoiceNumber(item.invoice_number || '')
    setEditSupplier(item.supplier_name || '')
    setEditDuplicateReview(item.duplicate_review_status || '')
    setEditReason('')
  }

  const handleCorrectionSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!editModalItem) return
    setSubmittingEdit(true)
    setActionMessage(null)

    const payload: Record<string, unknown> = {
      reason: editReason.trim(),
    }
    if (editQuantity.trim() !== '') payload.quantity = editQuantity.trim()
    if (editUnit.trim() !== '') payload.unit = editUnit.trim()
    if (editInvoiceNumber !== (editModalItem.invoice_number || '')) {
      payload.invoice_number = editInvoiceNumber.trim()
    }
    if (editSupplier !== (editModalItem.supplier_name || '')) {
      payload.supplier_name = editSupplier.trim()
    }
    if (
      editDuplicateReview &&
      editDuplicateReview !== editModalItem.duplicate_review_status
    ) {
      payload.duplicate_review_status = editDuplicateReview
    }

    const res = await api.patch<ActivityLedgerItem>(
      `/api/activities/${editModalItem.id}`,
      payload,
    )
    setSubmittingEdit(false)

    if (res.error) {
      setActionMessage({ type: 'error', text: res.error })
      return
    }

    setEditModalItem(null)
    setActionMessage({
      type: 'success',
      text: 'Correction saved with immutable audit revision and deterministic unit normalization.',
    })
    fetchLedger()
  }

  const handleVerifyRecord = async (item: ActivityLedgerItem) => {
    setVerifyingId(item.id)
    setActionMessage(null)
    const res = await api.post<ActivityLedgerItem>(`/api/activities/${item.id}/verify`, {
      notes: 'Verified via Source Activity Ledger inspector',
    })
    setVerifyingId(null)

    if (res.error) {
      setActionMessage({ type: 'error', text: res.error })
      return
    }
    setActionMessage({
      type: 'success',
      text: `Activity record verified and locked against immutable source evidence.`,
    })
    fetchLedger()
  }

  const handleOpenEvidenceFile = async (endpoint: string, download: boolean, filename?: string | null) => {
    const { url, error: dlErr } = await api.fetchBinaryUrl(endpoint)
    if (dlErr || !url) {
      setActionMessage({ type: 'error', text: dlErr || 'Failed to load evidence document' })
      return
    }
    if (download) {
      const link = document.createElement('a')
      link.href = url
      link.download = filename || 'evidence-document'
      document.body.appendChild(link)
      link.click()
      link.remove()
    } else {
      window.open(url, '_blank', 'noopener,noreferrer')
    }
  }

  return (
    <div className="space-y-6 max-w-7xl">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold tracking-tight">Source Activity Ledger</h1>
          <p className="text-muted-foreground mt-1">
            Auditable provenance, original vs. corrected figures, and deterministic Python Decimal unit normalizations.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={fetchLedger} disabled={loading}>
          <RefreshCw className={`h-4 w-4 mr-2 ${loading ? 'animate-spin' : ''}`} />
          Refresh Ledger
        </Button>
      </div>

      {/* Architectural Integrity Notice */}
      <Card className="border-emerald-200 bg-emerald-50/70 dark:border-emerald-900 dark:bg-emerald-950/30">
        <CardContent className="pt-4 pb-4 flex items-start gap-3">
          <ShieldCheck className="h-5 w-5 text-emerald-700 dark:text-emerald-400 mt-0.5 shrink-0" />
          <div className="text-xs text-emerald-900 dark:text-emerald-200 space-y-1">
            <p className="font-semibold">
              Audit Provenance Guarantee — Original Values Preserved, Deterministic Normalization Active
            </p>
            <p>
              Original measured or extracted quantities are never overwritten. Any human correction requires a written audit reason,
              creates an immutable revision, and re-runs Python <code className="font-mono">Decimal</code> normalization.
              AI-supplied confidence is shown only when provided by the extraction model.
            </p>
          </div>
        </CardContent>
      </Card>

      {/* Authentication Banner (if 401) */}
      {authRequired && (
        <Card className="border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-base flex items-center gap-2 text-amber-900 dark:text-amber-200">
              <KeyRound className="h-4 w-4" />
              Authentication Required
            </CardTitle>
            <CardDescription className="text-amber-800 dark:text-amber-300">
              Enter your Supabase JWT access token to query tenant-isolated organization ledger records.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveToken} className="flex flex-col sm:flex-row gap-2">
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste Bearer JWT token..."
                className="flex-1 rounded-md border bg-background px-3 py-2 text-sm"
              />
              <Button type="submit" size="sm">Connect Session</Button>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Action Feedback Banner */}
      {actionMessage && (
        <div
          className={`flex items-center justify-between rounded-md border px-4 py-3 text-sm ${
            actionMessage.type === 'success'
              ? 'border-green-300 bg-green-50 text-green-900'
              : 'border-red-300 bg-red-50 text-red-900'
          }`}
        >
          <span>{actionMessage.text}</span>
          <button onClick={() => setActionMessage(null)} className="ml-4 hover:opacity-70">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Summary KPIs */}
      {ledger?.summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Total Records</p>
              <p className="text-2xl font-bold mt-1">{ledger.summary.total_records}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Verified &amp; Locked</p>
              <p className="text-2xl font-bold text-green-600 mt-1">{ledger.summary.verified_count}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Needs Human Review</p>
              <p className="text-2xl font-bold text-amber-600 mt-1">{ledger.summary.needs_review_count}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <p className="text-xs text-muted-foreground">Duplicate Warnings</p>
              <p className="text-2xl font-bold text-rose-600 mt-1">{ledger.summary.duplicate_warning_count}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Filters & Search Toolbar */}
      <Card>
        <CardContent className="pt-4 pb-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            <div className="relative lg:col-span-2">
              <Search className="h-4 w-4 absolute left-3 top-2.5 text-muted-foreground" />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(1)
                }}
                placeholder="Search supplier, invoice, locator, unit..."
                className="w-full rounded-md border bg-background pl-9 pr-3 py-2 text-sm"
              />
            </div>

            {organizations.length > 0 && (
              <select
                value={selectedOrgId}
                onChange={(e) => {
                  setSelectedOrgId(e.target.value)
                  setPage(1)
                }}
                className="rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">All My Organizations</option>
                {organizations.map((org) => (
                  <option key={org.id} value={org.id}>{org.name}</option>
                ))}
              </select>
            )}

            <select
              value={activityTypeFilter}
              onChange={(e) => {
                setActivityTypeFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">All Categories</option>
              <option value="electricity">Electricity</option>
              <option value="diesel">Diesel</option>
              <option value="natural_gas">Natural Gas</option>
              <option value="supplier_declaration">Supplier Declaration</option>
              <option value="voice_note_explanation">Voice Note Gap</option>
            </select>

            <select
              value={verificationFilter}
              onChange={(e) => {
                setVerificationFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">All Verification States</option>
              <option value="verified">Verified</option>
              <option value="needs_review">Needs Review</option>
              <option value="unverified">Unverified</option>
              <option value="rejected">Rejected</option>
            </select>

            <div className="flex items-center gap-2">
              <select
                value={`${sortBy}:${sortOrder}`}
                onChange={(e) => {
                  const [sb, so] = e.target.value.split(':')
                  setSortBy(sb)
                  setSortOrder(so as 'asc' | 'desc')
                  setPage(1)
                }}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="created_at:desc">Newest First</option>
                <option value="created_at:asc">Oldest First</option>
                <option value="date_start:desc">Activity Date ↓</option>
                <option value="normalized_quantity:desc">Quantity ↓</option>
              </select>
            </div>
          </div>

          <div className="mt-3 flex items-center gap-4 text-xs">
            <label className="inline-flex items-center gap-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={duplicateOnly}
                onChange={(e) => {
                  setDuplicateOnly(e.target.checked)
                  setPage(1)
                }}
                className="rounded border-gray-300"
              />
              <span>Show only records with duplicate warnings</span>
            </label>
          </div>
        </CardContent>
      </Card>

      {/* Main Ledger Table */}
      <Card>
        <CardContent className="p-0">
          {loading ? (
            <div className="p-12 text-center text-sm text-muted-foreground">
              Loading source activity ledger...
            </div>
          ) : error ? (
            <div className="p-10 text-center space-y-3">
              <p className="text-sm text-red-600 font-medium">{error}</p>
              <Button variant="outline" size="sm" onClick={fetchLedger}>Retry</Button>
            </div>
          ) : !ledger || !Array.isArray(ledger.items) || ledger.items.length === 0 ? (
            <div className="p-12 text-center space-y-2">
              <FileSearch className="h-8 w-8 mx-auto text-muted-foreground" />
              <p className="font-medium text-sm">No activity records match your current filters</p>
              <p className="text-xs text-muted-foreground">
                Upload and extract evidence documents or create a manual ledger entry with source provenance.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-muted/40 text-xs text-muted-foreground uppercase">
                  <tr>
                    <th className="px-4 py-3 text-left">Category &amp; Dates</th>
                    <th className="px-4 py-3 text-left">Original Value</th>
                    <th className="px-4 py-3 text-left">Normalized Value</th>
                    <th className="px-4 py-3 text-left">Source &amp; Locator</th>
                    <th className="px-4 py-3 text-left">Conversion Rule</th>
                    <th className="px-4 py-3 text-left">Status &amp; Warnings</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {ledger.items.map((item) => {
                    const isVerified = item.verification_status === 'verified'
                    return (
                      <tr key={item.id} className="hover:bg-muted/20 align-top">
                        {/* Category & Dates */}
                        <td className="px-4 py-3 space-y-1">
                          <div className="font-medium capitalize">
                            {item.activity_type.replace(/_/g, ' ')}
                          </div>
                          {item.supplier_name && (
                            <div className="text-xs text-muted-foreground">{item.supplier_name}</div>
                          )}
                          {item.invoice_number && (
                            <div className="text-[11px] font-mono text-muted-foreground">
                              Inv: {item.invoice_number}
                            </div>
                          )}
                          {(item.date_start || item.date_end) && (
                            <div className="text-[11px] text-muted-foreground">
                              {item.date_start || '?'} → {item.date_end || item.date_start || '?'}
                            </div>
                          )}
                        </td>

                        {/* Original vs Corrected Value */}
                        <td className="px-4 py-3 space-y-1">
                          <div className="font-mono text-xs">
                            <span className="text-muted-foreground">Measured: </span>
                            <span className="font-semibold">
                              {formatDisplayNumber(item.original_quantity)} {item.original_unit || ''}
                            </span>
                          </div>
                          {item.is_corrected && (
                            <div className="font-mono text-xs text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/40 px-1.5 py-0.5 rounded inline-block">
                              Corrected: {formatDisplayNumber(item.corrected_quantity)} {item.corrected_unit || ''}
                            </div>
                          )}
                          <div className="text-[11px] text-muted-foreground">
                            {item.extraction_model
                              ? `Model: ${item.extraction_model}`
                              : 'Manual entry'}
                            {item.confidence !== null && item.confidence !== undefined
                              ? ` · Conf: ${(Number(item.confidence) * 100).toFixed(0)}%`
                              : ' · Conf: Not supplied'}
                          </div>
                        </td>

                        {/* Normalized Value */}
                        <td className="px-4 py-3">
                          {item.normalized_quantity ? (
                            <div className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                              {formatDisplayNumber(item.normalized_quantity)} {item.normalized_unit}
                            </div>
                          ) : (
                            <span className="text-xs text-amber-600">Not normalized</span>
                          )}
                        </td>

                        {/* Source & Locator */}
                        <td className="px-4 py-3 space-y-1 max-w-xs">
                          <div className="text-xs font-medium truncate">
                            {item.source_filename || (
                              <span className="text-red-600">No source file</span>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => openSourceInspector(item)}
                            className="text-left text-xs text-primary hover:underline flex items-center gap-1"
                          >
                            <ExternalLink className="h-3 w-3 shrink-0" />
                            <span className="truncate max-w-[200px]">
                              {item.source_locator || 'LOCATOR_UNAVAILABLE'}
                            </span>
                          </button>
                          {item.source_locator_status === 'missing' && (
                            <Badge variant="destructive" className="text-[10px]">Missing Locator</Badge>
                          )}
                        </td>

                        {/* Conversion Details */}
                        <td className="px-4 py-3 max-w-xs">
                          {item.latest_conversion ? (
                            <div className="space-y-0.5 text-xs">
                              <div className="font-mono text-[11px] break-words">
                                {item.latest_conversion.formula || item.latest_conversion.error_message}
                              </div>
                              <div className="text-[10px] text-muted-foreground">
                                {item.latest_conversion.rule_id} v{item.latest_conversion.rule_version}
                              </div>
                            </div>
                          ) : (
                            <span className="text-xs text-muted-foreground">—</span>
                          )}
                        </td>

                        {/* Status & Duplicate Warnings */}
                        <td className="px-4 py-3 space-y-1.5">
                          <VerificationBadge status={item.verification_status} />
                          {item.has_duplicate_warning && (
                            <div>
                              <Badge
                                variant={
                                  item.duplicate_review_status === 'confirmed_not_duplicate'
                                    ? 'outline'
                                    : 'destructive'
                                }
                                className="gap-1 text-[10px]"
                              >
                                <ShieldAlert className="h-3 w-3" />
                                {item.duplicate_review_status === 'confirmed_not_duplicate'
                                  ? 'False Positive Reviewed'
                                  : `${item.duplicate_warnings.length} Duplicate Warning(s)`}
                              </Badge>
                            </div>
                          )}
                        </td>

                        {/* Actions */}
                        <td className="px-4 py-3 text-right space-x-1 whitespace-nowrap">
                          <Button
                            variant="ghost"
                            size="sm"
                            title="Revision history"
                            onClick={() => openHistoryDrawer(item)}
                          >
                            <History className="h-3.5 w-3.5 mr-1" />
                            {item.revision_count}
                          </Button>

                          {isVerified ? (
                            <Button
                              variant="outline"
                              size="sm"
                              disabled
                              title="Approved/verified records are immutable"
                            >
                              <Lock className="h-3.5 w-3.5 mr-1" />
                              Locked
                            </Button>
                          ) : canWrite ? (
                            <>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => openCorrectionModal(item)}
                              >
                                <Edit3 className="h-3.5 w-3.5 mr-1" />
                                Correct
                              </Button>
                              <Button
                                variant="default"
                                size="sm"
                                disabled={verifyingId === item.id}
                                onClick={() => handleVerifyRecord(item)}
                              >
                                {verifyingId === item.id ? '...' : 'Verify'}
                              </Button>
                            </>
                          ) : (
                            <Badge variant="outline">Read Only</Badge>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>

        {/* Pagination */}
        {ledger && ledger.pages > 1 && (
          <div className="border-t px-4 py-3 flex items-center justify-between text-xs text-muted-foreground">
            <span>
              Page {ledger.page} of {ledger.pages} ({ledger.total} records)
            </span>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= ledger.pages}
                onClick={() => setPage((p) => p + 1)}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* Source Provenance Inspector Modal */}
      {sourceModalItem && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-2xl max-h-[85vh] overflow-y-auto">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-lg">Source Evidence &amp; Provenance Inspector</CardTitle>
                <CardDescription>Immutable document hash and exact locator metadata</CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setSourceModalItem(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
              {sourceLoading ? (
                <p className="text-muted-foreground">Loading provenance metadata...</p>
              ) : sourceDetail ? (
                <>
                  <div className="grid grid-cols-2 gap-3 rounded-md border p-3 bg-muted/20 text-xs">
                    <div>
                      <span className="text-muted-foreground block">Filename</span>
                      <span className="font-medium">{sourceDetail.original_filename || 'Missing file'}</span>
                    </div>
                    <div>
                      <span className="text-muted-foreground block">Storage Integrity</span>
                      <span className={sourceDetail.file_exists_in_storage ? 'text-green-600 font-medium' : 'text-red-600 font-medium'}>
                        {sourceDetail.file_exists_in_storage ? 'Verified in private storage' : 'Missing from storage'}
                      </span>
                    </div>
                    <div className="col-span-2">
                      <span className="text-muted-foreground block">SHA-256 Content Hash</span>
                      <code className="font-mono break-all text-[11px]">
                        {sourceDetail.file_hash_sha256 || 'Unavailable'}
                      </code>
                    </div>
                    <div>
                      <span className="text-muted-foreground block">Source Locator</span>
                      <code className="font-mono text-[11px]">{sourceDetail.source_locator}</code>
                    </div>
                    <div>
                      <span className="text-muted-foreground block">Locator Status</span>
                      <span className="capitalize font-medium">{sourceDetail.source_locator_status}</span>
                    </div>
                  </div>

                  {sourceDetail.source_text && (
                    <div>
                      <p className="text-xs font-medium text-muted-foreground mb-1">Verbatim Source Text / Transcript</p>
                      <pre className="rounded-md border bg-muted/30 p-3 text-xs whitespace-pre-wrap font-mono">
                        {sourceDetail.source_text}
                      </pre>
                    </div>
                  )}

                  {sourceModalItem.duplicate_warnings.length > 0 && (
                    <div className="rounded-md border border-red-200 bg-red-50 p-3 space-y-1">
                      <p className="text-xs font-semibold text-red-800">Duplicate Detection Warnings</p>
                      {sourceModalItem.duplicate_warnings.map((w, idx) => (
                        <p key={idx} className="text-xs text-red-700">
                          • [{w.warning_type}] {w.message}
                        </p>
                      ))}
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2 pt-2">
                    {sourceDetail.preview_url && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleOpenEvidenceFile(sourceDetail.preview_url!, false, sourceDetail.original_filename)}
                      >
                        <ExternalLink className="h-4 w-4 mr-1.5" />
                        Preview Original
                      </Button>
                    )}
                    {sourceDetail.download_url && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => handleOpenEvidenceFile(sourceDetail.download_url!, true, sourceDetail.original_filename)}
                      >
                        <Download className="h-4 w-4 mr-1.5" />
                        Download Original
                      </Button>
                    )}
                  </div>
                </>
              ) : (
                <p className="text-red-600">Could not load provenance details.</p>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Revision History Modal */}
      {historyModalItem && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-2xl max-h-[85vh] overflow-y-auto">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-lg">Immutable Revision History</CardTitle>
                <CardDescription>
                  Original extracted/measured: {formatDisplayNumber(historyModalItem.original_quantity)}{' '}
                  {historyModalItem.original_unit || ''}
                </CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setHistoryModalItem(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-3">
              {historyLoading ? (
                <p className="text-sm text-muted-foreground">Loading revisions...</p>
              ) : revisions.length === 0 ? (
                <p className="text-sm text-muted-foreground">No manual revisions recorded for this item.</p>
              ) : (
                revisions.map((rev) => (
                  <div key={rev.id} className="rounded-md border p-3 text-xs space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">
                        Revision #{rev.revision_number} ({rev.field_changed})
                      </span>
                      <span className="text-muted-foreground">
                        {new Date(rev.created_at).toLocaleString()}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] bg-muted/40 p-2 rounded">
                      {formatDisplayNumber(rev.previous_value)} {rev.previous_unit || ''} →{' '}
                      <span className="font-semibold">
                        {formatDisplayNumber(rev.new_value)} {rev.new_unit || ''}
                      </span>
                      {rev.new_normalized_value && (
                        <span className="text-emerald-700 ml-2">
                          (Normalized: {formatDisplayNumber(rev.new_normalized_value)} {rev.new_normalized_unit})
                        </span>
                      )}
                    </div>
                    <p><span className="font-medium">Reason:</span> {rev.reason}</p>
                    <p className="text-muted-foreground">
                      Corrected by: {rev.corrected_by_email || rev.corrected_by}
                    </p>
                  </div>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {/* Manual Correction Modal (Mandatory Reason) */}
      {editModalItem && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <Card className="w-full max-w-lg">
            <CardHeader className="flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-lg">Correct Activity Record</CardTitle>
                <CardDescription>
                  Original measured/extracted value ({formatDisplayNumber(editModalItem.original_quantity)}{' '}
                  {editModalItem.original_unit}) remains preserved in audit history.
                </CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => setEditModalItem(null)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleCorrectionSubmit} className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-medium block mb-1">Corrected Quantity</label>
                    <input
                      type="text"
                      value={editQuantity}
                      onChange={(e) => setEditQuantity(e.target.value)}
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm font-mono"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-medium block mb-1">Corrected Unit</label>
                    <input
                      type="text"
                      value={editUnit}
                      onChange={(e) => setEditUnit(e.target.value)}
                      placeholder="kWh, MWh, litres, kL, m3, miles, tonnes"
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="text-xs font-medium block mb-1">Supplier Name</label>
                    <input
                      type="text"
                      value={editSupplier}
                      onChange={(e) => setEditSupplier(e.target.value)}
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-medium block mb-1">Invoice Number</label>
                    <input
                      type="text"
                      value={editInvoiceNumber}
                      onChange={(e) => setEditInvoiceNumber(e.target.value)}
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    />
                  </div>
                </div>

                {editModalItem.has_duplicate_warning && (
                  <div>
                    <label className="text-xs font-medium block mb-1">Duplicate Warning Review</label>
                    <select
                      value={editDuplicateReview}
                      onChange={(e) => setEditDuplicateReview(e.target.value)}
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    >
                      <option value="warning">Keep Warning Active</option>
                      <option value="confirmed_not_duplicate">Dismiss as False Positive (Not Duplicate)</option>
                      <option value="confirmed_duplicate">Confirm Duplicate</option>
                    </select>
                  </div>
                )}

                <div>
                  <label className="text-xs font-medium block mb-1">
                    Mandatory Correction Reason <span className="text-red-600">*</span>
                  </label>
                  <textarea
                    required
                    minLength={3}
                    rows={3}
                    value={editReason}
                    onChange={(e) => setEditReason(e.target.value)}
                    placeholder="Explain why this value is being corrected (e.g. OCR misread decimal point on page 2)..."
                    className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                  />
                </div>

                <div className="flex justify-end gap-2 pt-2">
                  <Button type="button" variant="outline" onClick={() => setEditModalItem(null)}>
                    Cancel
                  </Button>
                  <Button type="submit" disabled={submittingEdit || editReason.trim().length < 3}>
                    {submittingEdit ? 'Saving...' : 'Save Revision'}
                  </Button>
                </div>
              </form>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
