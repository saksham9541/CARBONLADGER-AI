export interface CoverageBucket {
  label: string
  start_date: string
  end_date: string
  status: 'COVERED' | 'COVERED_ZERO_CONSUMPTION' | 'NOT_APPLICABLE' | 'UNVERIFIED_EVIDENCE' | 'MISSING' | string
  activity_ids: string[]
  evidence_ids: string[]
  note: string
}

export interface PeriodCoverage {
  frequency: 'monthly' | 'quarterly' | 'annual' | 'custom' | string
  total_expected_buckets: number
  applicable_buckets: number
  not_applicable_buckets: number
  covered_buckets: number
  zero_consumption_buckets: number
  unverified_buckets: number
  missing_buckets: number
  coverage_pct: number
  buckets: CoverageBucket[]
}

export interface GapResolutionHistoryItem {
  id: string
  org_id: string
  gap_id: string
  action: string
  previous_status: string
  new_status: string
  resolution_note: string
  evidence_file_id: string | null
  actor_id: string | null
  actor_role: string | null
  created_at: string
}

export interface EvidenceGap {
  id: string
  org_id: string
  reporting_period_id: string
  issue_type: string
  severity: 'CRITICAL' | 'HIGH' | 'WARNING' | string
  title: string
  description: string
  affected_activity_id: string | null
  affected_evidence_id: string | null
  affected_calculation_id: string | null
  recommended_action: string
  status: 'OPEN' | 'RESOLVED' | 'DOCUMENTED_EXCEPTION' | 'REOPENED' | string
  resolution_note: string | null
  resolved_by: string | null
  resolved_at: string | null
  details: Record<string, unknown> | null
  detected_at: string
  updated_at: string
}

export interface EvidenceGapDetail extends EvidenceGap {
  resolutions: GapResolutionHistoryItem[]
}

export interface GapSummaryResponse {
  reporting_period_id: string
  org_id: string
  period_name: string
  total_gaps: number
  open_critical_count: number
  unresolved_high_count: number
  open_warning_count: number
  resolved_count: number
  documented_exception_count: number
  can_approve: boolean
  coverage: PeriodCoverage
  gaps: EvidenceGap[]
}

export interface WorksheetVersionSummary {
  id: string
  org_id: string
  period_id: string
  version_number: number
  total_emissions_t_co2e: string
  scope1_t_co2e: string
  scope2_t_co2e: string
  scope3_t_co2e: string
  status: string
  workflow_status:
    | 'DRAFT'
    | 'GAP_REVIEW'
    | 'SUBMITTED'
    | 'UNDER_REVIEW'
    | 'CHANGES_REQUESTED'
    | 'APPROVED'
    | 'REJECTED'
    | 'FINALIZED'
    | string
  calculation_run_id: string | null
  is_stale: boolean
  stale_reason: string | null
  enforce_separation_of_duties: boolean
  submitted_by: string | null
  submitted_at: string | null
  approved_by: string | null
  approved_at: string | null
  finalized_by: string | null
  finalized_at: string | null
  snapshot_data: Record<string, unknown> | null
  created_by: string | null
  created_at: string
}

export interface ApprovalRequestItem {
  id: string
  org_id: string
  reporting_period_id: string
  worksheet_version_id: string
  submitted_by: string | null
  submitted_at: string
  assigned_auditor_id: string | null
  status: string
  submission_note: string | null
  created_at: string
  updated_at: string
}

export interface BlockingGateSummary {
  can_approve: boolean
  blocking_critical_count: number
  blocking_high_count: number
  blocking_critical_ids: string[]
  blocking_high_ids: string[]
  warning_ids: string[]
  blocking_titles: string[]
}

export interface WorksheetApprovalStatusResponse {
  worksheet: WorksheetVersionSummary
  period_name: string
  latest_request: ApprovalRequestItem | null
  gate: BlockingGateSummary
  coverage: PeriodCoverage
  available_versions: WorksheetVersionSummary[]
}

export interface ApprovalDecisionItem {
  id: string
  org_id: string
  approval_request_id: string
  worksheet_version_id: string
  actor_id: string | null
  actor_role: string | null
  action: string
  from_status: string
  to_status: string
  comment: string | null
  reason: string | null
  blocking_gaps_checked: Record<string, unknown> | null
  created_at: string
}

export interface WorkflowEventItem {
  id: string
  org_id: string
  reporting_period_id: string | null
  worksheet_version_id: string | null
  gap_id: string | null
  actor_id: string | null
  actor_role: string | null
  event_type: string
  from_status: string | null
  to_status: string | null
  message: string
  metadata_json: Record<string, unknown> | null
  created_at: string
}

export interface WorksheetApprovalHistoryResponse {
  worksheet_id: string
  period_id: string
  decisions: ApprovalDecisionItem[]
  events: WorkflowEventItem[]
}
