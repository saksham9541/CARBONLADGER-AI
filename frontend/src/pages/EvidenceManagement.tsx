import React, { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Eye,
  FileAudio,
  FileImage,
  FileSpreadsheet,
  FileText,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { useToast } from '@/contexts/ToastContext'
import {
  useDeleteEvidenceMutation,
  useEvidenceActivities,
  useEvidenceFiles,
  useEvidenceJobs,
  useReprocessEvidenceMutation,
  useTriggerExtractionMutation,
} from '@/hooks/useCarbonQueries'
import { api } from '@/lib/api'
import type { EvidenceDetailResponse, EvidenceFileItem } from '@/types/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { ConfirmDialog, Dialog } from '@/components/ui/dialog'
import { AuthRequiredBanner, EmptyState, ErrorState } from '@/components/ui/empty-state'
import { TableSkeleton } from '@/components/ui/skeleton'

const MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024
const ACCEPTED_EXTENSIONS = ['.pdf', '.jpg', '.jpeg', '.png', '.webp', '.xlsx', '.csv', '.wav', '.mp3', '.m4a']

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function FileTypeIcon({ fileType }: { fileType: string }) {
  switch (fileType) {
    case 'pdf':
      return <FileText className="h-4 w-4 text-red-600" />
    case 'image':
      return <FileImage className="h-4 w-4 text-blue-600" />
    case 'excel':
    case 'csv':
      return <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
    case 'audio':
      return <FileAudio className="h-4 w-4 text-purple-600" />
    default:
      return <FileText className="h-4 w-4 text-muted-foreground" />
  }
}

export function EvidenceManagement() {
  const qc = useQueryClient()
  const toast = useToast()
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrgId,
    periods,
    selectedPeriodId,
    canWrite,
    globalSearch,
  } = useWorkspace()

  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const [uploadPeriodId, setUploadPeriodId] = useState<string>(selectedPeriodId || '')
  const [dragActive, setDragActive] = useState<boolean>(false)
  const [uploading, setUploading] = useState<boolean>(false)
  const [uploadProgress, setUploadProgress] = useState<number>(0)
  const [validationError, setValidationError] = useState<string | null>(null)

  const [detailFile, setDetailFile] = useState<EvidenceFileItem | null>(null)
  const [previewBlobUrl, setPreviewBlobUrl] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<EvidenceFileItem | null>(null)

  const filesQuery = useEvidenceFiles(selectedOrgId)
  const jobsQuery = useEvidenceJobs(selectedOrgId, detailFile?.id ?? null)
  const activitiesQuery = useEvidenceActivities(selectedOrgId, detailFile?.id ?? null)

  const extractMutation = useTriggerExtractionMutation(selectedOrgId)
  const reprocessMutation = useReprocessEvidenceMutation(selectedOrgId)
  const deleteMutation = useDeleteEvidenceMutation(selectedOrgId)

  const validateAndUpload = async (file: File) => {
    setValidationError(null)
    if (!selectedOrgId) {
      setValidationError('Select an active organization before uploading evidence.')
      return
    }
    const lowerName = file.name.toLowerCase()
    const validExt = ACCEPTED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
    if (!validExt) {
      setValidationError(
        `Unsupported file format '${file.name}'. Allowed formats: PDF, JPG/JPEG, PNG, WEBP, XLSX, CSV, WAV, MP3, M4A.`,
      )
      return
    }
    if (file.size <= 0) {
      setValidationError('Uploaded file is empty (0 bytes).')
      return
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setValidationError(`File exceeds 25 MB limit (${formatBytes(file.size)}).`)
      return
    }

    const fd = new FormData()
    fd.append('file', file)
    const effectivePeriod = uploadPeriodId || selectedPeriodId
    if (effectivePeriod) fd.append('period_id', effectivePeriod)

    setUploading(true)
    setUploadProgress(5)
    const res = await api.uploadWithProgress<EvidenceDetailResponse>(
      `/api/organizations/${selectedOrgId}/evidence/upload`,
      fd,
      (pct) => setUploadProgress(pct),
    )
    setUploading(false)
    setUploadProgress(0)

    if (res.data) {
      toast.success('Evidence uploaded', `${file.name} ingested and hashed safely.`)
      qc.invalidateQueries({ queryKey: ['evidence-files', selectedOrgId] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['coverage'] })
    } else {
      const msg = res.error || 'Upload rejected by backend validation'
      setValidationError(msg)
      toast.error('Upload failed', msg)
    }
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setDragActive(false)
    if (!canWrite) return
    const dropped = e.dataTransfer.files?.[0]
    if (dropped) void validateAndUpload(dropped)
  }

  const handlePreview = async (ev: EvidenceFileItem) => {
    setDetailFile(ev)
    setPreviewBlobUrl(null)
    if (ev.file_type === 'pdf' || ev.file_type === 'image' || ev.file_type === 'audio') {
      const res = await api.fetchBinaryUrl(`/api/organizations/${selectedOrgId}/evidence/${ev.id}/preview`)
      if (res.url) setPreviewBlobUrl(res.url)
    }
  }

  const handleDownload = async (ev: EvidenceFileItem) => {
    const res = await api.fetchBinaryUrl(`/api/organizations/${selectedOrgId}/evidence/${ev.id}/download`)
    if (res.url) {
      const a = document.createElement('a')
      a.href = res.url
      a.download = ev.original_name
      document.body.appendChild(a)
      a.click()
      a.remove()
    } else {
      toast.error('Download failed', res.error || 'Unable to download private evidence file')
    }
  }

  const filteredItems = (filesQuery.data?.items ?? []).filter((f) => {
    if (!globalSearch.trim()) return true
    const q = globalSearch.toLowerCase()
    return f.original_name.toLowerCase().includes(q) || f.file_type.toLowerCase().includes(q)
  })

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Evidence Management</h1>
          <p className="text-sm text-muted-foreground">
            Upload utility bills, fuel invoices, supplier workbooks, and audio notes with SHA-256 integrity hashing and Nexus AI extraction.
          </p>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => filesQuery.refetch()}
          disabled={!isAuthenticated || filesQuery.isFetching}
        >
          <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${filesQuery.isFetching ? 'animate-spin' : ''}`} />
          Refresh
        </Button>
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && (
        <>
          {/* Upload card */}
          {canWrite ? (
            <Card className="cl-card-shadow">
              <CardHeader className="pb-3">
                <CardTitle className="text-base">Upload Multimodal Evidence</CardTitle>
                <CardDescription>
                  Supported: PDF, JPG/JPEG, PNG, WEBP, XLSX, CSV, WAV, MP3, M4A (max 25 MB). Private storage URLs are never exposed.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="min-w-[240px]">
                    <label htmlFor="ev-period-select" className="mb-1 block text-xs font-medium text-muted-foreground">
                      Link to Reporting Period
                    </label>
                    <select
                      id="ev-period-select"
                      value={uploadPeriodId || selectedPeriodId}
                      onChange={(e) => setUploadPeriodId(e.target.value)}
                      className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                    >
                      <option value="">Unassigned (Organization-wide)</option>
                      {periods.map((p) => (
                        <option key={p.id} value={p.id}>{p.name} ({p.start_date} – {p.end_date})</option>
                      ))}
                    </select>
                  </div>
                </div>

                <div
                  onDragOver={(e) => {
                    e.preventDefault()
                    setDragActive(true)
                  }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={handleDrop}
                  className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
                    dragActive
                      ? 'border-primary bg-primary/5'
                      : 'border-border bg-muted/20 hover:border-primary/60'
                  }`}
                >
                  <Upload className="h-8 w-8 text-primary mb-2" />
                  <p className="text-sm font-medium">Drag and drop an evidence file here</p>
                  <p className="text-xs text-muted-foreground mt-1">
                    or browse from your computer
                  </p>
                  <input
                    ref={fileInputRef}
                    type="file"
                    aria-label="Choose evidence file"
                    accept={ACCEPTED_EXTENSIONS.join(',')}
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) void validateAndUpload(f)
                      e.target.value = ''
                    }}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="mt-3"
                    disabled={uploading}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    Select Evidence File
                  </Button>
                </div>

                {uploading && (
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-medium">
                      <span>Uploading & hashing evidence…</span>
                      <span>{uploadProgress}%</span>
                    </div>
                    <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                      <div
                        className="h-full bg-primary transition-all duration-150"
                        style={{ width: `${uploadProgress}%` }}
                      />
                    </div>
                  </div>
                )}

                {validationError && (
                  <div className="rounded-lg border border-red-300 bg-red-50 px-3.5 py-2.5 text-xs text-red-900 dark:border-red-800 dark:bg-red-950/30 dark:text-red-200">
                    {validationError}
                  </div>
                )}
              </CardContent>
            </Card>
          ) : (
            <Card className="border-dashed bg-muted/30">
              <CardContent className="py-3 text-xs text-muted-foreground">
                Auditor read-only view: evidence uploads, extraction triggers, and deletions require Analyst or Admin membership.
              </CardContent>
            </Card>
          )}

          {/* Evidence Files Table */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-3">
              <CardTitle className="text-base">
                Uploaded Evidence Documents ({filteredItems.length})
              </CardTitle>
              <CardDescription>
                Cryptographic SHA-256 digests prevent silent tampering or unnoticed duplicate uploads.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {filesQuery.isError ? (
                <ErrorState
                  message={(filesQuery.error as Error).message}
                  onRetry={() => filesQuery.refetch()}
                />
              ) : filesQuery.isLoading ? (
                <TableSkeleton rows={5} />
              ) : filteredItems.length === 0 ? (
                <EmptyState
                  icon={<FileText className="h-9 w-9" />}
                  title="No evidence files uploaded"
                  description="Upload your first electricity bill PDF, fuel invoice photo, supplier XLSX/CSV, or voice note above."
                />
              ) : (
                <ResponsiveTable>
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="border-b bg-muted/30 text-xs uppercase text-muted-foreground">
                        <th className="py-2.5 px-3">Document</th>
                        <th className="py-2.5 px-3">Format & Size</th>
                        <th className="py-2.5 px-3">SHA-256 Integrity</th>
                        <th className="py-2.5 px-3">Extraction Status</th>
                        <th className="py-2.5 px-3 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {filteredItems.map((ev) => (
                        <tr key={ev.id} className="hover:bg-muted/20">
                          <td className="py-3 px-3">
                            <div className="flex items-center gap-2 font-medium">
                              <FileTypeIcon fileType={ev.file_type} />
                              <span>{ev.original_name}</span>
                            </div>
                            {ev.has_duplicate_hash_warning && (
                              <Badge variant="warning" className="mt-1 gap-1 text-[10px]">
                                <AlertTriangle className="h-3 w-3" /> Duplicate SHA-256 hash
                              </Badge>
                            )}
                          </td>
                          <td className="py-3 px-3 text-xs text-muted-foreground">
                            <div className="uppercase font-medium text-foreground">{ev.file_type}</div>
                            <div>{formatBytes(ev.size_bytes)}</div>
                          </td>
                          <td className="py-3 px-3 font-mono text-xs text-muted-foreground">
                            {ev.file_hash.slice(0, 14)}…
                          </td>
                          <td className="py-3 px-3">
                            <Badge
                              variant={
                                ev.latest_job_status === 'completed'
                                  ? 'success'
                                  : ev.latest_job_status === 'failed'
                                    ? 'destructive'
                                    : 'secondary'
                              }
                            >
                              {ev.latest_job_status || 'pending'}
                            </Badge>
                          </td>
                          <td className="py-3 px-3 text-right space-x-1.5 whitespace-nowrap">
                            {canWrite && (
                              <Button
                                variant="default"
                                size="sm"
                                disabled={extractMutation.isPending}
                                onClick={() => {
                                  extractMutation.mutate(ev.id, {
                                    onSuccess: () => toast.success('Nexus extraction completed', ev.original_name),
                                    onError: (err) => toast.error('Extraction failed', (err as Error).message),
                                  })
                                }}
                              >
                                <Sparkles className="mr-1 h-3.5 w-3.5" /> Extract AI
                              </Button>
                            )}
                            <Button variant="outline" size="sm" onClick={() => handlePreview(ev)}>
                              <Eye className="mr-1 h-3.5 w-3.5" /> Inspect
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              aria-label={`Download ${ev.original_name}`}
                              onClick={() => handleDownload(ev)}
                            >
                              <Download className="h-3.5 w-3.5" />
                            </Button>
                            {canWrite && (
                              <Button
                                variant="outline"
                                size="sm"
                                aria-label={`Delete ${ev.original_name}`}
                                onClick={() => setDeleteTarget(ev)}
                              >
                                <Trash2 className="h-3.5 w-3.5 text-destructive" />
                              </Button>
                            )}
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

      {/* Evidence Detail & Preview Dialog */}
      <Dialog
        open={Boolean(detailFile)}
        onClose={() => {
          setDetailFile(null)
          setPreviewBlobUrl(null)
        }}
        title={detailFile?.original_name || 'Evidence Details'}
        description={
          detailFile
            ? `${detailFile.mime_type} · ${formatBytes(detailFile.size_bytes)} · SHA-256 ${detailFile.file_hash}`
            : undefined
        }
        maxWidthClass="max-w-3xl"
      >
        {detailFile && (
          <div className="space-y-4 text-xs">
            {previewBlobUrl && (
              <div className="rounded-lg border bg-muted/20 p-3">
                {detailFile.file_type === 'image' ? (
                  <img src={previewBlobUrl} alt={detailFile.original_name} className="max-h-72 mx-auto rounded" />
                ) : detailFile.file_type === 'pdf' ? (
                  <iframe title={detailFile.original_name} src={previewBlobUrl} className="h-72 w-full rounded" />
                ) : (
                  <audio controls src={previewBlobUrl} className="w-full" />
                )}
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              {canWrite && (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={reprocessMutation.isPending}
                  onClick={() =>
                    reprocessMutation.mutate(detailFile.id, {
                      onSuccess: () => toast.success('Intake reprocessed', detailFile.original_name),
                      onError: (e) => toast.error('Reprocess failed', (e as Error).message),
                    })
                  }
                >
                  Re-run Document Parsing
                </Button>
              )}
              <Button size="sm" variant="outline" onClick={() => handleDownload(detailFile)}>
                <Download className="mr-1.5 h-3.5 w-3.5" /> Download Original
              </Button>
            </div>

            <div>
              <h3 className="font-semibold text-sm mb-1.5">Extraction Jobs</h3>
              {(jobsQuery.data ?? []).length === 0 ? (
                <p className="text-muted-foreground">No extraction jobs found.</p>
              ) : (
                <div className="space-y-2">
                  {jobsQuery.data!.map((job) => (
                    <div key={job.id} className="rounded-lg border p-3">
                      <div className="flex items-center justify-between font-medium">
                        <span>Status: {job.status} {job.model_name ? `(${job.model_name})` : ''}</span>
                        <span className="text-muted-foreground">{new Date(job.created_at).toLocaleString()}</span>
                      </div>
                      {job.error_message && <p className="mt-1 text-red-600">{job.error_message}</p>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h3 className="font-semibold text-sm mb-1.5">Linked Activity Records</h3>
              {(activitiesQuery.data ?? []).length === 0 ? (
                <p className="text-muted-foreground">No extracted activity records linked yet.</p>
              ) : (
                <div className="space-y-1.5">
                  {activitiesQuery.data!.map((a) => (
                    <div key={a.id} className="flex items-center justify-between rounded border p-2.5">
                      <div>
                        <span className="font-medium">{a.evidence_type}</span> ·{' '}
                        <span>{a.raw_value ?? '—'} {a.raw_unit ?? ''}</span>
                      </div>
                      <Badge variant="outline" className="gap-1">
                        <CheckCircle2 className="h-3 w-3" /> {a.status}
                      </Badge>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </Dialog>

      {/* Soft Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (!deleteTarget) return
          deleteMutation.mutate(deleteTarget.id, {
            onSuccess: () => {
              toast.success('Evidence deleted', deleteTarget.original_name)
              setDeleteTarget(null)
            },
            onError: (err) => toast.error('Delete failed', (err as Error).message),
          })
        }}
        title="Delete Evidence File"
        description={`Soft-delete '${deleteTarget?.original_name || ''}'? Any activity referencing this file will flag MISSING_EVIDENCE until replaced.`}
        confirmLabel="Delete Evidence"
        confirmVariant="destructive"
        loading={deleteMutation.isPending}
      />
    </div>
  )
}
