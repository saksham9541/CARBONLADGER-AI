import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, apiOrThrow, type PaginatedResponse } from '@/lib/api'
import type {
  ActivityLedgerItem,
  ActivityRevision,
  ActivitySourceProvenance,
  CalculationLogItem,
  CalculationResultItem,
  CalculationRun,
  CandidateFactor,
  EmissionFactorSet,
  EmissionFactorSetDetail,
  EvidenceActivitySummary,
  EvidenceDetailResponse,
  EvidenceFileItem,
  EvidenceFileListResponse,
  EvidenceGapDetail,
  ExtractionJobItem,
  FactorPreview,
  GapSummaryResponse,
  LedgerResponse,
  PeriodCoverage,
  WorksheetApprovalHistoryResponse,
  WorksheetApprovalStatusResponse,
  WorksheetVersionSummary,
} from '@/types/api'

export function useEvidenceFiles(orgId: string, periodId?: string) {
  return useQuery({
    queryKey: ['evidence-files', orgId, periodId || 'all'],
    queryFn: () => {
      const qs = periodId ? `?period_id=${encodeURIComponent(periodId)}&limit=100` : '?limit=100'
      return apiOrThrow(api.get<EvidenceFileListResponse>(`/api/organizations/${orgId}/evidence${qs}`))
    },
    enabled: Boolean(orgId),
  })
}

export function useEvidenceDetail(orgId: string, fileId: string | null) {
  return useQuery({
    queryKey: ['evidence-detail', orgId, fileId],
    queryFn: () =>
      apiOrThrow(api.get<EvidenceDetailResponse>(`/api/organizations/${orgId}/evidence/${fileId}`)),
    enabled: Boolean(orgId && fileId),
  })
}

export function useEvidenceJobs(orgId: string, fileId: string | null) {
  return useQuery({
    queryKey: ['evidence-jobs', orgId, fileId],
    queryFn: () =>
      apiOrThrow(api.get<ExtractionJobItem[]>(`/api/organizations/${orgId}/evidence/${fileId}/jobs`)),
    enabled: Boolean(orgId && fileId),
  })
}

export function useEvidenceActivities(orgId: string, fileId: string | null) {
  return useQuery({
    queryKey: ['evidence-activities', orgId, fileId],
    queryFn: () =>
      apiOrThrow(
        api.get<EvidenceActivitySummary[]>(`/api/organizations/${orgId}/evidence/${fileId}/activities`),
      ),
    enabled: Boolean(orgId && fileId),
  })
}

export function useTriggerExtractionMutation(orgId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) =>
      apiOrThrow(api.post(`/api/organizations/${orgId}/evidence/${fileId}/extract`, {})),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['evidence-files', orgId] })
      qc.invalidateQueries({ queryKey: ['evidence-detail', orgId] })
      qc.invalidateQueries({ queryKey: ['evidence-jobs', orgId] })
      qc.invalidateQueries({ queryKey: ['evidence-activities', orgId] })
      qc.invalidateQueries({ queryKey: ['ledger'] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
    },
  })
}

export function useReprocessEvidenceMutation(orgId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) =>
      apiOrThrow(api.post(`/api/organizations/${orgId}/evidence/${fileId}/reprocess`, {})),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['evidence-files', orgId] })
      qc.invalidateQueries({ queryKey: ['evidence-jobs', orgId] })
    },
  })
}

export function useDeleteEvidenceMutation(orgId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (fileId: string) =>
      apiOrThrow(api.delete(`/api/organizations/${orgId}/evidence/${fileId}`)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['evidence-files', orgId] })
      qc.invalidateQueries({ queryKey: ['ledger'] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['coverage'] })
    },
  })
}

export interface LedgerQueryParams {
  orgId: string
  periodId?: string
  search?: string
  activityType?: string
  verificationStatus?: string
  duplicateOnly?: boolean
  sortBy?: string
  sortOrder?: 'asc' | 'desc'
  page?: number
  size?: number
}

export function useLedgerQuery(params: LedgerQueryParams) {
  const qs = new URLSearchParams()
  if (params.orgId) qs.set('organization_id', params.orgId)
  if (params.periodId) qs.set('reporting_period_id', params.periodId)
  if (params.search) qs.set('search', params.search)
  if (params.activityType) qs.set('activity_type', params.activityType)
  if (params.verificationStatus) qs.set('verification_status', params.verificationStatus)
  if (params.duplicateOnly) qs.set('duplicate_only', 'true')
  qs.set('sort_by', params.sortBy || 'created_at')
  qs.set('sort_order', params.sortOrder || 'desc')
  qs.set('page', String(params.page || 1))
  qs.set('size', String(params.size || 15))

  return useQuery({
    queryKey: ['ledger', params],
    queryFn: () => apiOrThrow(api.get<LedgerResponse>(`/api/ledger?${qs.toString()}`)),
    enabled: Boolean(params.orgId),
  })
}

export function useActivityProvenance(activityId: string | null) {
  return useQuery({
    queryKey: ['activity-source', activityId],
    queryFn: () =>
      apiOrThrow(api.get<ActivitySourceProvenance>(`/api/activities/${activityId}/source`)),
    enabled: Boolean(activityId),
  })
}

export function useActivityHistory(activityId: string | null) {
  return useQuery({
    queryKey: ['activity-history', activityId],
    queryFn: () =>
      apiOrThrow(api.get<ActivityRevision[]>(`/api/activities/${activityId}/history`)),
    enabled: Boolean(activityId),
  })
}

export function useVerifyActivityMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ activityId, notes }: { activityId: string; notes?: string }) =>
      apiOrThrow(
        api.post<ActivityLedgerItem>(`/api/activities/${activityId}/verify`, {
          verification_notes: notes,
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['ledger'] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['coverage'] })
      qc.invalidateQueries({ queryKey: ['calculations'] })
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
    },
  })
}

export function usePatchActivityMutation() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ activityId, payload }: { activityId: string; payload: Record<string, unknown> }) =>
      apiOrThrow(api.patch<ActivityLedgerItem>(`/api/activities/${activityId}`, payload)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['ledger'] })
      qc.invalidateQueries({ queryKey: ['activity-history'] })
      qc.invalidateQueries({ queryKey: ['gaps'] })
      qc.invalidateQueries({ queryKey: ['coverage'] })
      qc.invalidateQueries({ queryKey: ['calculations'] })
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
    },
  })
}

export function useFactorSets(orgId: string, includePublic = true, approvalStatus?: string) {
  const qs = new URLSearchParams()
  if (orgId) qs.set('organization_id', orgId)
  qs.set('include_public', String(includePublic))
  if (approvalStatus) qs.set('approval_status', approvalStatus)
  qs.set('size', '50')

  return useQuery({
    queryKey: ['factor-sets', orgId, includePublic, approvalStatus || 'all'],
    queryFn: () =>
      apiOrThrow(api.get<PaginatedResponse<EmissionFactorSet>>(`/api/emission-factor-sets?${qs.toString()}`)),
    enabled: Boolean(orgId),
  })
}

export function useFactorSetDetail(setId: string | null) {
  return useQuery({
    queryKey: ['factor-set-detail', setId],
    queryFn: () =>
      apiOrThrow(api.get<EmissionFactorSetDetail>(`/api/emission-factor-sets/${setId}`)),
    enabled: Boolean(setId),
  })
}

export function usePreviewFactorsMutation() {
  return useMutation({
    mutationFn: (formData: FormData) =>
      apiOrThrow(api.upload<FactorPreview>('/api/emission-factors/preview', formData)),
  })
}

export function useCalculationRuns(orgId: string, periodId?: string) {
  const qs = new URLSearchParams()
  if (orgId) qs.set('organization_id', orgId)
  if (periodId) qs.set('reporting_period_id', periodId)
  qs.set('size', '25')

  return useQuery({
    queryKey: ['calculations', orgId, periodId || 'all'],
    queryFn: () =>
      apiOrThrow(api.get<PaginatedResponse<CalculationRun>>(`/api/calculations?${qs.toString()}`)),
    enabled: Boolean(orgId),
  })
}

export function useCalculationRunResults(runId: string | null, statusFilter?: string) {
  const qs = statusFilter ? `?calculation_status=${encodeURIComponent(statusFilter)}&size=100` : '?size=100'
  return useQuery({
    queryKey: ['calculation-results', runId, statusFilter || 'all'],
    queryFn: () =>
      apiOrThrow(
        api.get<PaginatedResponse<CalculationResultItem>>(`/api/calculations/${runId}/results${qs}`),
      ),
    enabled: Boolean(runId),
  })
}

export function useCalculationRunLogs(runId: string | null) {
  return useQuery({
    queryKey: ['calculation-logs', runId],
    queryFn: () => apiOrThrow(api.get<CalculationLogItem[]>(`/api/calculations/${runId}/logs`)),
    enabled: Boolean(runId),
  })
}

export function useCandidateFactors(activityId: string | null) {
  return useQuery({
    queryKey: ['factor-matches', activityId],
    queryFn: () =>
      apiOrThrow(
        api.get<{ candidates: CandidateFactor[] }>(`/api/activities/${activityId}/factor-matches`),
      ),
    enabled: Boolean(activityId),
  })
}

export function usePeriodGaps(periodId: string, severity?: string, status?: string) {
  const qs = new URLSearchParams()
  if (severity && severity !== 'ALL') qs.set('severity', severity)
  if (status && status !== 'ALL') qs.set('status', status)
  const suffix = qs.toString() ? `?${qs.toString()}` : ''

  return useQuery({
    queryKey: ['gaps', periodId, severity || 'ALL', status || 'ALL'],
    queryFn: () => apiOrThrow(api.get<GapSummaryResponse>(`/api/reporting-periods/${periodId}/gaps${suffix}`)),
    enabled: Boolean(periodId),
  })
}

export function usePeriodCoverage(periodId: string) {
  return useQuery({
    queryKey: ['coverage', periodId],
    queryFn: () => apiOrThrow(api.get<PeriodCoverage>(`/api/reporting-periods/${periodId}/coverage`)),
    enabled: Boolean(periodId),
  })
}

export function useGapDetail(gapId: string | null) {
  return useQuery({
    queryKey: ['gap-detail', gapId],
    queryFn: () => apiOrThrow(api.get<EvidenceGapDetail>(`/api/evidence-gaps/${gapId}`)),
    enabled: Boolean(gapId),
  })
}

export function useScanGapsMutation(periodId: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiOrThrow(api.post<GapSummaryResponse>(`/api/reporting-periods/${periodId}/gaps/scan`, {})),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['gaps', periodId] })
      qc.invalidateQueries({ queryKey: ['coverage', periodId] })
      qc.invalidateQueries({ queryKey: ['worksheet-approval'] })
    },
  })
}

export function usePeriodWorksheets(periodId: string) {
  return useQuery({
    queryKey: ['period-worksheets', periodId],
    queryFn: () =>
      apiOrThrow(api.get<WorksheetVersionSummary[]>(`/api/reporting-periods/${periodId}/worksheets`)),
    enabled: Boolean(periodId),
  })
}

export function useWorksheetApprovalStatus(targetId: string) {
  return useQuery({
    queryKey: ['worksheet-approval', targetId],
    queryFn: () =>
      apiOrThrow(api.get<WorksheetApprovalStatusResponse>(`/api/worksheets/${targetId}/approval-status`)),
    enabled: Boolean(targetId),
  })
}

export function useWorksheetApprovalHistory(targetId: string) {
  return useQuery({
    queryKey: ['worksheet-history', targetId],
    queryFn: () =>
      apiOrThrow(
        api.get<WorksheetApprovalHistoryResponse>(`/api/worksheets/${targetId}/approval-history`),
      ),
    enabled: Boolean(targetId),
  })
}

export function usePeriodAnalyticsBundle(orgId: string, periodId: string) {
  const runsQuery = useCalculationRuns(orgId, periodId)
  const latestRun = runsQuery.data?.items?.[0] ?? null
  const resultsQuery = useCalculationRunResults(latestRun?.id ?? null)
  return { runsQuery, latestRun, resultsQuery }
}

export type { EvidenceFileItem }
