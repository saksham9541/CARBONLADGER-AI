import { useEffect, useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  Lock,
  Pause,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Volume2,
} from 'lucide-react'
import { useToast } from '@/contexts/ToastContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import {
  useCalculationRuns,
  usePeriodWorksheets,
  useReportDetail,
  useReports,
} from '@/hooks/useCarbonQueries'
import { api, apiOrThrow } from '@/lib/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { Dialog } from '@/components/ui/dialog'
import { AuthRequiredBanner, EmptyState, ErrorState } from '@/components/ui/empty-state'
import { TableSkeleton } from '@/components/ui/skeleton'
import type { ReportDetailItem, ReportSummaryItem, WorksheetVersionSummary } from '@/types/api'

function formatSeconds(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '0:00'
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${s < 10 ? '0' : ''}${s}`
}

export function Reports() {
  const qc = useQueryClient()
  const toast = useToast()
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrgId,
    selectedOrganization,
    selectedPeriodId,
    selectedPeriod,
    canWrite,
    preferences,
  } = useWorkspace()

  const reportsQuery = useReports(selectedOrgId, selectedPeriodId || undefined)
  const worksheetsQuery = usePeriodWorksheets(selectedPeriodId)
  const runsQuery = useCalculationRuns(selectedOrgId, selectedPeriodId)

  const [selectedReportId, setSelectedReportId] = useState<string | null>(null)
  const reportsList = Array.isArray(reportsQuery.data) ? reportsQuery.data : []
  const worksheetsList = Array.isArray(worksheetsQuery.data) ? worksheetsQuery.data : []
  const activeReportId = selectedReportId || reportsList[0]?.id || null
  const detailQuery = useReportDetail(activeReportId)
  const activeDetail: ReportDetailItem | undefined = detailQuery.data

  // Generate Report Modal
  const [genOpen, setGenOpen] = useState<boolean>(false)
  const [reportTitle, setReportTitle] = useState<string>('')
  const [reportType, setReportType] = useState<string>('full_inventory')
  const [selectedWsId, setSelectedWsId] = useState<string>('')
  const [selectedRunId, setSelectedRunId] = useState<string>('')

  // Manual Narrative Modal (fallback when Nexus fails/unavailable)
  const [manualOpen, setManualOpen] = useState<boolean>(false)
  const [manualExec, setManualExec] = useState<string>('')
  const [manualScope, setManualScope] = useState<string>('')
  const [manualGaps, setManualGaps] = useState<string>('')
  const [manualNext, setManualNext] = useState<string>('')

  // Protected Binary Downloads & Voice Audio Player State
  const [downloadingKey, setDownloadingKey] = useState<string | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [isPlaying, setIsPlaying] = useState<boolean>(false)
  const [currentTime, setCurrentTime] = useState<number>(0)
  const [measuredElDuration, setMeasuredElDuration] = useState<number>(0)

  // Clean up Blob URL when changing reports/voice summaries
  useEffect(() => {
    setIsPlaying(false)
    setCurrentTime(0)
    setMeasuredElDuration(0)
    setAudioUrl((prev) => {
      if (prev) URL.revokeObjectURL(prev)
      return null
    })
  }, [activeReportId, activeDetail?.latest_voice_summary?.id])

  const generateReportMutation = useMutation({
    mutationFn: () =>
      apiOrThrow(
        api.post<ReportDetailItem>('/api/reports/generate', {
          organization_id: selectedOrgId,
          reporting_period_id: selectedPeriodId,
          title: reportTitle.trim() || undefined,
          report_type: reportType,
          worksheet_version_id: selectedWsId || undefined,
          calculation_run_id: selectedRunId || undefined,
        }),
      ),
    onSuccess: (created) => {
      toast.success('Audit report generated', `Created version v${created.report_version} (${created.workflow_status}).`)
      setGenOpen(false)
      setReportTitle('')
      setSelectedReportId(created.id)
      qc.invalidateQueries({ queryKey: ['reports'] })
      qc.invalidateQueries({ queryKey: ['report-detail', created.id] })
    },
    onError: (err) => toast.error('Report generation failed', (err as Error).message),
  })

  const generateNarrativeMutation = useMutation({
    mutationFn: (reportId: string) =>
      apiOrThrow(api.post(`/api/reports/${reportId}/generate-narrative`, {})),
    onSuccess: () => {
      toast.success('AI narrative generated', 'All numerical claims & citations verified against snapshot.')
      qc.invalidateQueries({ queryKey: ['reports'] })
      qc.invalidateQueries({ queryKey: ['report-detail', activeReportId] })
    },
    onError: (err) => toast.error('Narrative generation failed', (err as Error).message),
  })

  const saveManualNarrativeMutation = useMutation({
    mutationFn: (reportId: string) =>
      apiOrThrow(
        api.post(`/api/reports/${reportId}/narrative/manual`, {
          sections: {
            executive_overview: manualExec.trim(),
            scope_analysis: manualScope.trim(),
            limitations_and_gaps: manualGaps.trim(),
            approval_and_next_steps: manualNext.trim(),
          },
          citations: [],
        }),
      ),
    onSuccess: () => {
      toast.success('Manual narrative saved', 'Validated against immutable report snapshot.')
      setManualOpen(false)
      qc.invalidateQueries({ queryKey: ['reports'] })
      qc.invalidateQueries({ queryKey: ['report-detail', activeReportId] })
    },
    onError: (err) => toast.error('Validation failed', (err as Error).message),
  })

  const generateVoiceMutation = useMutation({
    mutationFn: (reportId: string) =>
      apiOrThrow(api.post(`/api/reports/${reportId}/generate-voice-summary`, {})),
    onSuccess: () => {
      toast.success('Voice summary generated', 'Spoken management brief stored in private archive.')
      qc.invalidateQueries({ queryKey: ['reports'] })
      qc.invalidateQueries({ queryKey: ['report-detail', activeReportId] })
    },
    onError: (err) => toast.error('Voice summary failed', (err as Error).message),
  })

  const handleProtectedDownload = async (endpoint: string, filename: string, key: string) => {
    setDownloadingKey(key)
    const { url, error } = await api.fetchBinaryUrl(endpoint)
    setDownloadingKey(null)
    if (error || !url) {
      toast.error('Download failed', error || 'Unable to download protected file.')
      return
    }
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  const handleSnapshotJsonDownload = async (report: ReportSummaryItem) => {
    try {
      const snap = await apiOrThrow(api.get(`/api/reports/${report.id}/snapshot`))
      const blob = new Blob([JSON.stringify(snap, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `report_v${report.report_version}_snapshot.json`
      document.body.appendChild(a)
      a.click()
      a.remove()
      URL.revokeObjectURL(url)
    } catch (err) {
      toast.error('Snapshot download failed', (err as Error).message)
    }
  }

  const downloadFrozenWorksheetJson = (ws: WorksheetVersionSummary) => {
    if (!ws.snapshot_data) return
    const blob = new Blob([JSON.stringify(ws.snapshot_data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `worksheet_v${ws.version_number}_${selectedPeriod?.name || ws.period_id}_snapshot.json`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  const handleTogglePlayPause = async () => {
    if (!activeDetail) return
    if (isPlaying && audioRef.current) {
      audioRef.current.pause()
      setIsPlaying(false)
      return
    }
    if (!audioUrl) {
      const { url, error } = await api.fetchBinaryUrl(`/api/reports/${activeDetail.id}/voice-summary/audio`)
      if (error || !url) {
        toast.error('Audio playback failed', error || 'Could not stream protected audio summary.')
        return
      }
      setAudioUrl(url)
      // Wait next microtask so <audio src={url}> binds before play()
      setTimeout(() => {
        if (audioRef.current) {
          audioRef.current.play().then(() => setIsPlaying(true)).catch(() => {})
        }
      }, 40)
      return
    }
    if (audioRef.current) {
      await audioRef.current.play()
      setIsPlaying(true)
    }
  }

  const handleSeek = (val: number) => {
    setCurrentTime(val)
    if (audioRef.current) {
      audioRef.current.currentTime = val
    }
  }

  const latestWs = worksheetsList[0]
  const totalDurationDisplay =
    activeDetail?.latest_voice_summary?.actual_duration_seconds ??
    (measuredElDuration > 0 ? measuredElDuration : null)

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Audit Reports, Narrative & Voice Brief</h1>
          <p className="text-sm text-muted-foreground">
            Immutable report snapshots, ReportLab PDFs, multi-sheet Excel workbooks, grounded Nexus narratives, and ~60s audio summaries.
          </p>
        </div>
        {isAuthenticated && canWrite && (
          <Button
            disabled={!selectedOrgId || !selectedPeriodId}
            onClick={() => setGenOpen(true)}
          >
            <Plus className="mr-1.5 h-4 w-4" /> Generate Report
          </Button>
        )}
      </div>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && reportsQuery.isError && (
        <ErrorState
          message={(reportsQuery.error as Error).message}
          onRetry={() => reportsQuery.refetch()}
        />
      )}

      {isAuthenticated && (
        <>
          {/* Generated Audit Report Versions Table */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <FileText className="h-4 w-4 text-primary" /> Versioned Audit Reports
              </CardTitle>
              <CardDescription>
                {selectedOrganization?.name || 'Organization'} · {selectedPeriod?.name || 'All periods'}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {reportsQuery.isLoading ? (
                <TableSkeleton rows={3} />
              ) : reportsList.length === 0 ? (
                <EmptyState
                  icon={<FileCheck2 className="h-9 w-9" />}
                  title="No generated audit reports yet"
                  description="Generate an immutable PDF and Excel audit package from your verified reporting period data."
                  action={
                    canWrite && selectedPeriodId ? (
                      <Button size="sm" onClick={() => setGenOpen(true)}>
                        <Plus className="mr-1.5 h-4 w-4" /> Generate Report
                      </Button>
                    ) : undefined
                  }
                />
              ) : (
                <ResponsiveTable>
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                        <th className="py-2.5 px-3">Report Name</th>
                        <th className="py-2.5 px-3">Version</th>
                        <th className="py-2.5 px-3">Generation</th>
                        <th className="py-2.5 px-3">Approval Status</th>
                        <th className="py-2.5 px-3 text-right">Total Emissions</th>
                        <th className="py-2.5 px-3">Generated / Finalized</th>
                        <th className="py-2.5 px-3 text-right">Downloads</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {reportsList.map((r) => (
                        <tr
                          key={r.id}
                          onClick={() => setSelectedReportId(r.id)}
                          className={`cursor-pointer hover:bg-muted/30 ${
                            activeReportId === r.id ? 'bg-primary/5' : ''
                          }`}
                        >
                          <td className="py-3 px-3">
                            <div className="font-semibold text-sm">{r.title}</div>
                            <div className="text-muted-foreground capitalize">{r.report_type.replace(/_/g, ' ')}</div>
                          </td>
                          <td className="py-3 px-3 font-mono font-semibold">v{r.report_version}</td>
                          <td className="py-3 px-3">
                            <Badge
                              variant={
                                r.generation_status === 'COMPLETED'
                                  ? 'success'
                                  : r.generation_status === 'FAILED'
                                    ? 'destructive'
                                    : 'warning'
                              }
                            >
                              {r.generation_status}
                            </Badge>
                          </td>
                          <td className="py-3 px-3">
                            <div className="flex flex-wrap items-center gap-1">
                              <Badge
                                variant={
                                  !r.is_draft_label &&
                                  (r.workflow_status === 'FINALIZED' || r.workflow_status === 'APPROVED')
                                    ? 'success'
                                    : 'warning'
                                }
                                className="gap-1"
                              >
                                {r.workflow_status === 'FINALIZED' && !r.is_stale && <Lock className="h-3 w-3" />}
                                {r.is_draft_label ? `DRAFT · ${r.workflow_status}` : r.workflow_status}
                              </Badge>
                              {r.is_stale && (
                                <Badge variant="destructive" className="gap-1">
                                  <AlertTriangle className="h-3 w-3" /> STALE
                                </Badge>
                              )}
                            </div>
                          </td>
                          <td className="py-3 px-3 text-right font-semibold">
                            {r.total_emissions_t_co2e !== null && r.total_emissions_t_co2e !== undefined
                              ? `${Number(r.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e`
                              : '—'}
                          </td>
                          <td className="py-3 px-3 text-muted-foreground">
                            <div>Gen: {new Date(r.generated_at).toLocaleDateString()}</div>
                            <div>Fin: {r.finalized_at ? new Date(r.finalized_at).toLocaleDateString() : '—'}</div>
                          </td>
                          <td
                            className="py-3 px-3 text-right"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <div className="inline-flex items-center gap-1.5">
                              {r.has_pdf && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={downloadingKey === `pdf-${r.id}`}
                                  onClick={() =>
                                    handleProtectedDownload(
                                      `/api/reports/${r.id}/download/pdf`,
                                      `carbonledger_report_v${r.report_version}.pdf`,
                                      `pdf-${r.id}`,
                                    )
                                  }
                                >
                                  <Download className="mr-1 h-3.5 w-3.5" /> PDF
                                </Button>
                              )}
                              {r.has_xlsx && (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={downloadingKey === `xlsx-${r.id}`}
                                  onClick={() =>
                                    handleProtectedDownload(
                                      `/api/reports/${r.id}/download/xlsx`,
                                      `carbonledger_workbook_v${r.report_version}.xlsx`,
                                      `xlsx-${r.id}`,
                                    )
                                  }
                                >
                                  <FileSpreadsheet className="mr-1 h-3.5 w-3.5" /> Excel
                                </Button>
                              )}
                              {r.snapshot_id && (
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  onClick={() => handleSnapshotJsonDownload(r)}
                                >
                                  JSON
                                </Button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </ResponsiveTable>
              )}
            </CardContent>
          </Card>

          {/* Selected Report Detail: AI Narrative & 60s Voice Summary */}
          {activeDetail && (
            <div className="grid gap-4 lg:grid-cols-2">
              {/* Narrative Card */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-2 flex flex-row items-start justify-between gap-2">
                  <div>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Sparkles className="h-4 w-4 text-primary" /> Management Narrative (v{activeDetail.report_version})
                    </CardTitle>
                    <CardDescription>
                      Strictly separated from deterministic emissions figures; every number and citation is verified against the immutable snapshot.
                    </CardDescription>
                  </div>
                  {canWrite && (
                    <div className="flex gap-1.5 shrink-0">
                      <Button
                        size="sm"
                        disabled={generateNarrativeMutation.isPending}
                        onClick={() => generateNarrativeMutation.mutate(activeDetail.id)}
                      >
                        <RefreshCw className={`mr-1 h-3.5 w-3.5 ${generateNarrativeMutation.isPending ? 'animate-spin' : ''}`} />
                        {activeDetail.latest_narrative ? 'Regenerate AI' : 'Generate AI Narrative'}
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => setManualOpen(true)}>
                        Manual
                      </Button>
                    </div>
                  )}
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  {/* Authoritative Numbers Box */}
                  <div className="rounded-lg border bg-emerald-50/60 dark:bg-emerald-950/20 p-3 flex items-center justify-between">
                    <div>
                      <div className="font-semibold text-emerald-900 dark:text-emerald-200 flex items-center gap-1.5">
                        <ShieldCheck className="h-4 w-4" /> Authoritative Calculated Total
                      </div>
                      <div className="text-muted-foreground">
                        Snapshot Hash: <code className="font-mono">{activeDetail.snapshot_hash?.slice(0, 18) || '—'}</code>
                      </div>
                    </div>
                    <div className="text-base font-bold text-primary">
                      {activeDetail.total_emissions_t_co2e
                        ? `${Number(activeDetail.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e`
                        : '—'}
                    </div>
                  </div>

                  {activeDetail.is_stale && (
                    <div className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-destructive">
                      <strong>Stale Snapshot Warning:</strong> {activeDetail.stale_reason || 'Underlying data changed after this report version was generated.'}
                    </div>
                  )}

                  {!activeDetail.latest_narrative ? (
                    <div className="rounded-lg border border-dashed p-4 text-muted-foreground">
                      No management narrative generated yet for v{activeDetail.report_version}. Generate via Nexus AI or author manually.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant={activeDetail.latest_narrative.validation_passed ? 'success' : 'destructive'}>
                          {activeDetail.latest_narrative.validation_passed ? 'Numerically Grounded' : 'Validation Failed'}
                        </Badge>
                        <Badge variant="outline">{activeDetail.latest_narrative.source_type}</Badge>
                        {activeDetail.latest_narrative.model_used && (
                          <Badge variant="secondary">{activeDetail.latest_narrative.model_used}</Badge>
                        )}
                      </div>
                      <div className="space-y-2 rounded-lg border bg-muted/20 p-3 whitespace-pre-wrap leading-relaxed">
                        {activeDetail.latest_narrative.full_text}
                      </div>
                      {activeDetail.latest_narrative.citations.length > 0 && (
                        <div>
                          <div className="font-semibold flex items-center gap-1 mb-1">
                            <BookOpen className="h-3.5 w-3.5 text-primary" /> Verified Snapshot Citations
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {activeDetail.latest_narrative.citations.map((c, idx) => (
                              <span
                                key={idx}
                                className="inline-flex items-center gap-1 rounded border bg-background px-2 py-0.5 text-[11px]"
                              >
                                <CheckCircle2 className="h-3 w-3 text-emerald-600" />
                                <span className="font-medium">{c.claim_summary}</span>
                                <span className="font-mono text-muted-foreground">
                                  ({c.ref_type}: {String(c.ref_id).slice(0, 12)})
                                </span>
                              </span>
                            ))}
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </CardContent>
              </Card>

              {/* Voice Summary Player Card */}
              <Card className="cl-card-shadow">
                <CardHeader className="pb-2 flex flex-row items-start justify-between gap-2">
                  <div>
                    <CardTitle className="flex items-center gap-2 text-base">
                      <Volume2 className="h-4 w-4 text-primary" /> ~60s Voice Management Summary
                    </CardTitle>
                    <CardDescription>
                      Spoken briefing generated through server-side TTS provider from validated snapshot data.
                    </CardDescription>
                  </div>
                  {canWrite && (
                    <Button
                      size="sm"
                      disabled={generateVoiceMutation.isPending}
                      onClick={() => generateVoiceMutation.mutate(activeDetail.id)}
                    >
                      <RefreshCw className={`mr-1 h-3.5 w-3.5 ${generateVoiceMutation.isPending ? 'animate-spin' : ''}`} />
                      {activeDetail.latest_voice_summary ? 'Regenerate Audio' : 'Generate Voice Summary'}
                    </Button>
                  )}
                </CardHeader>
                <CardContent className="space-y-3 text-xs">
                  {!activeDetail.latest_voice_summary ? (
                    <div className="rounded-lg border border-dashed p-4 text-muted-foreground">
                      No voice summary audio generated yet for v{activeDetail.report_version}.
                    </div>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge
                          variant={
                            activeDetail.latest_voice_summary.status === 'COMPLETED'
                              ? 'success'
                              : 'destructive'
                          }
                        >
                          {activeDetail.latest_voice_summary.status}
                        </Badge>
                        <Badge variant="outline">
                          Provider: {activeDetail.latest_voice_summary.provider}
                        </Badge>
                        <Badge variant="secondary">
                          {activeDetail.latest_voice_summary.word_count} words
                        </Badge>
                        {totalDurationDisplay !== null && (
                          <Badge variant="outline">
                            Measured Duration: {totalDurationDisplay.toFixed(1)}s
                          </Badge>
                        )}
                      </div>

                      {activeDetail.latest_voice_summary.error_message && (
                        <div className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-destructive">
                          {activeDetail.latest_voice_summary.error_message}
                        </div>
                      )}

                      {activeDetail.latest_voice_summary.audio_available && (
                        <div className="rounded-lg border bg-muted/30 p-3 space-y-2">
                          <audio
                            ref={audioRef}
                            src={audioUrl || undefined}
                            onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
                            onLoadedMetadata={(e) => {
                              if (Number.isFinite(e.currentTarget.duration)) {
                                setMeasuredElDuration(e.currentTarget.duration)
                              }
                            }}
                            onEnded={() => setIsPlaying(false)}
                          />
                          <div className="flex items-center gap-3">
                            <Button
                              size="sm"
                              aria-label={isPlaying ? 'Pause voice summary' : 'Play voice summary'}
                              onClick={handleTogglePlayPause}
                            >
                              {isPlaying ? (
                                <><Pause className="mr-1 h-3.5 w-3.5" /> Pause</>
                              ) : (
                                <><Play className="mr-1 h-3.5 w-3.5" /> Play</>
                              )}
                            </Button>
                            <input
                              type="range"
                              aria-label="Voice summary playback progress"
                              className="flex-1 accent-primary"
                              min={0}
                              max={totalDurationDisplay || 60}
                              step={0.1}
                              value={currentTime}
                              onChange={(e) => handleSeek(Number(e.target.value))}
                            />
                            <span className="font-mono text-[11px] text-muted-foreground min-w-[78px] text-right">
                              {formatSeconds(currentTime)} /{' '}
                              {totalDurationDisplay !== null ? formatSeconds(totalDurationDisplay) : '--:--'}
                            </span>
                          </div>
                        </div>
                      )}

                      <div className="rounded-lg border bg-muted/20 p-3 leading-relaxed">
                        <div className="font-semibold mb-1 text-muted-foreground uppercase text-[10px]">
                          Spoken Briefing Transcript
                        </div>
                        {activeDetail.latest_voice_summary.summary_text}
                      </div>
                    </>
                  )}
                </CardContent>
              </Card>
            </div>
          )}

          {/* Preserved Period Worksheet Statements */}
          <Card className="cl-card-shadow">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center gap-2 text-base">
                <Lock className="h-4 w-4 text-primary" /> Underlying Calculation Worksheet Versions
              </CardTitle>
              <CardDescription>
                Approval-controlled inventory worksheet baselines powering generated audit reports.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {worksheetsQuery.isLoading ? (
                <TableSkeleton rows={2} />
              ) : worksheetsList.length === 0 ? (
                <p className="text-xs text-muted-foreground py-2">No worksheet versions submitted yet for this period.</p>
              ) : (
                <ResponsiveTable>
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b bg-muted/30 uppercase text-muted-foreground">
                        <th className="py-2 px-3">Worksheet</th>
                        <th className="py-2 px-3">Workflow Status</th>
                        <th className="py-2 px-3 text-right">Total tCO2e</th>
                        <th className="py-2 px-3 text-right">Raw Frozen JSON</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {worksheetsList.map((ws) => (
                        <tr key={ws.id} className="hover:bg-muted/20">
                          <td className="py-2 px-3 font-mono font-semibold">v{ws.version_number}</td>
                          <td className="py-2 px-3">
                            <Badge
                              variant={
                                ws.workflow_status === 'FINALIZED' || ws.workflow_status === 'APPROVED'
                                  ? 'success'
                                  : 'warning'
                              }
                            >
                              {ws.workflow_status}{ws.is_stale ? ' · STALE' : ''}
                            </Badge>
                          </td>
                          <td className="py-2 px-3 text-right font-semibold">
                            {Number(ws.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e
                          </td>
                          <td className="py-2 px-3 text-right">
                            {ws.snapshot_data ? (
                              <Button variant="ghost" size="sm" onClick={() => downloadFrozenWorksheetJson(ws)}>
                                <Download className="mr-1 h-3.5 w-3.5" /> Snapshot JSON
                              </Button>
                            ) : (
                              <span className="text-muted-foreground">Pending submission</span>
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

      {/* Generate Report Dialog */}
      <Dialog
        open={genOpen}
        onClose={() => setGenOpen(false)}
        title="Generate Audit Report Package"
        description="Creates an immutable point-in-time snapshot, 17-section ReportLab PDF, and 8-sheet openpyxl workbook."
      >
        <div className="space-y-3 text-xs">
          {(!latestWs || !['APPROVED', 'FINALIZED'].includes(latestWs.workflow_status) || latestWs.is_stale) && (
            <div className="rounded-md border border-amber-300 bg-amber-50 p-2.5 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
              Latest worksheet is unapproved or stale ({latestWs?.workflow_status || 'DRAFT'}). The generated PDF and Excel files will carry prominent <strong>DRAFT</strong> labeling.
            </div>
          )}
          <div>
            <label className="font-medium block mb-1">Report Title (optional)</label>
            <input
              type="text"
              className="w-full rounded-md border bg-background px-2.5 py-1.5 text-sm"
              placeholder={`GHG Audit Report — ${selectedPeriod?.name || 'Period'}`}
              value={reportTitle}
              onChange={(e) => setReportTitle(e.target.value)}
            />
          </div>
          <div>
            <label className="font-medium block mb-1">Report Type</label>
            <select
              className="w-full rounded-md border bg-background px-2 py-1.5 text-sm"
              value={reportType}
              onChange={(e) => setReportType(e.target.value)}
            >
              <option value="full_inventory">Full Inventory Audit Report</option>
              <option value="auditor_package">Auditor Verification Package</option>
              <option value="executive_summary">Executive Summary Report</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="font-medium block mb-1">Worksheet Version</label>
              <select
                className="w-full rounded-md border bg-background px-2 py-1.5 text-xs"
                value={selectedWsId}
                onChange={(e) => setSelectedWsId(e.target.value)}
              >
                <option value="">Latest Worksheet</option>
                {worksheetsList.map((ws) => (
                  <option key={ws.id} value={ws.id}>
                    v{ws.version_number} ({ws.workflow_status})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="font-medium block mb-1">Calculation Run</label>
              <select
                className="w-full rounded-md border bg-background px-2 py-1.5 text-xs"
                value={selectedRunId}
                onChange={(e) => setSelectedRunId(e.target.value)}
              >
                <option value="">Default Run</option>
                {(runsQuery.data?.items ?? []).map((run) => (
                  <option key={run.id} value={run.id}>
                    {run.id.slice(0, 8)} · {Number(run.total_emissions_t_co2e).toFixed(2)}t
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" size="sm" onClick={() => setGenOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={generateReportMutation.isPending}
              onClick={() => generateReportMutation.mutate()}
            >
              {generateReportMutation.isPending ? 'Generating PDF & XLSX…' : 'Generate Audit Package'}
            </Button>
          </div>
        </div>
      </Dialog>

      {/* Manual Narrative Fallback Modal */}
      <Dialog
        open={manualOpen}
        onClose={() => setManualOpen(false)}
        title="Author Grounded Management Narrative"
        description="Fallback authoring workflow when Nexus AI is unavailable. All numerical values are checked against snapshot totals."
      >
        <div className="space-y-2.5 text-xs">
          <div>
            <label className="font-medium block mb-1">Executive Overview</label>
            <textarea
              rows={2}
              className="w-full rounded-md border bg-background px-2 py-1.5"
              value={manualExec}
              onChange={(e) => setManualExec(e.target.value)}
            />
          </div>
          <div>
            <label className="font-medium block mb-1">Scope Breakdown</label>
            <textarea
              rows={2}
              className="w-full rounded-md border bg-background px-2 py-1.5"
              value={manualScope}
              onChange={(e) => setManualScope(e.target.value)}
            />
          </div>
          <div>
            <label className="font-medium block mb-1">Coverage & Limitations</label>
            <textarea
              rows={2}
              className="w-full rounded-md border bg-background px-2 py-1.5"
              value={manualGaps}
              onChange={(e) => setManualGaps(e.target.value)}
            />
          </div>
          <div>
            <label className="font-medium block mb-1">Approval & Next Steps</label>
            <textarea
              rows={2}
              className="w-full rounded-md border bg-background px-2 py-1.5"
              value={manualNext}
              onChange={(e) => setManualNext(e.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" size="sm" onClick={() => setManualOpen(false)}>
              Cancel
            </Button>
            <Button
              size="sm"
              disabled={
                !activeDetail ||
                (!manualExec.trim() && !manualScope.trim()) ||
                saveManualNarrativeMutation.isPending
              }
              onClick={() => activeDetail && saveManualNarrativeMutation.mutate(activeDetail.id)}
            >
              Validate & Save Narrative
            </Button>
          </div>
        </div>
      </Dialog>
    </div>
  )
}
