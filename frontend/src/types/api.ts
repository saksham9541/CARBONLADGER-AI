export * from './ledger'
export * from './factorsAndCalculations'
export * from './workflow'

export type OrganizationRole = 'admin' | 'analyst' | 'auditor'

export interface OrganizationDetail {
  id: string
  name: string
  slug: string
  country: string
  created_at: string
  updated_at: string
}

export interface OrganizationMember {
  id: string
  org_id: string
  user_id: string
  email?: string | null
  full_name?: string | null
  role: OrganizationRole | string
  status: string
  created_at: string
}

export interface EvidenceFileItem {
  id: string
  org_id: string
  period_id?: string | null
  facility_id?: string | null
  original_name: string
  storage_path: string
  file_hash: string
  file_type: 'pdf' | 'image' | 'excel' | 'csv' | 'audio' | string
  mime_type: string
  size_bytes: number
  uploaded_by?: string | null
  uploaded_at: string
  is_deleted: boolean
  latest_job_status?: string | null
  duplicate_file_ids: string[]
  has_duplicate_hash_warning: boolean
}

export interface ExtractionJobItem {
  id: string
  org_id: string
  file_id: string
  status: 'pending' | 'running' | 'completed' | 'failed' | string
  model_name?: string | null
  model_version?: string | null
  extracted_data?: Record<string, unknown> | null
  started_at?: string | null
  completed_at?: string | null
  error_message?: string | null
  created_at: string
}

export interface EvidenceDetailResponse {
  file: EvidenceFileItem
  latest_job?: ExtractionJobItem | null
}

export interface EvidenceFileListResponse {
  items: EvidenceFileItem[]
  total: number
}

export interface EvidenceActivitySummary {
  id: string
  org_id: string
  period_id?: string | null
  file_id?: string | null
  facility_id?: string | null
  job_id?: string | null
  evidence_reference?: string | null
  evidence_type: string
  raw_value?: string | null
  raw_unit?: string | null
  raw_date_start?: string | null
  raw_date_end?: string | null
  confidence?: string | null
  normalised_value?: string | null
  normalised_unit?: string | null
  status: string
  created_at: string
  updated_at: string
}

export interface AnalyticsOverviewResponse {
  org_id: string
  reporting_period_id?: string | null
  period_name?: string | null
  calculation_run_id?: string | null
  worksheet_version_id?: string | null
  worksheet_workflow_status?: string | null
  is_approved_baseline: boolean
  classification_version: string
  total_emissions_kg_co2e: string
  total_emissions_t_co2e: string
  scope1_t_co2e: string
  scope2_t_co2e: string
  scope3_t_co2e: string
  unclassified_t_co2e: string
  scope1_pct: string
  scope2_pct: string
  scope3_pct: string
  record_count: number
  unclassified_count: number
  unclassified_activity_ids: string[]
  excluded_duplicate_count: number
  completeness_pct: string
  open_critical_gaps: number
  data_quality_warnings: string[]
}

export interface ScopeShareItem {
  scope: string
  kg_co2e: string
  t_co2e: string
  pct_of_total: string
  record_count: number
}

export interface Scope3CategoryBreakdownItem {
  category_number: number
  category_name: string
  direction: string
  description: string
  applicability_status: string
  justification?: string | null
  methodology?: string | null
  classification_version: string
  reporting_period_id?: string | null
  updated_at?: string | null
  kg_co2e: string
  t_co2e: string
  pct_of_total: string
  record_count: number
}

export interface ScopeBreakdownResponse {
  org_id: string
  reporting_period_id?: string | null
  is_approved_baseline: boolean
  total_emissions_t_co2e: string
  scopes: ScopeShareItem[]
  scope3_categories: Scope3CategoryBreakdownItem[]
  data_quality_warnings: string[]
}

export interface MonthlyTrendPoint {
  month: string
  total_kg_co2e: string
  total_t_co2e: string
  scope1_t_co2e: string
  scope2_t_co2e: string
  scope3_t_co2e: string
  unclassified_t_co2e: string
  record_count: number
}

export interface MonthlyTrendResponse {
  org_id: string
  reporting_period_id?: string | null
  is_approved_baseline: boolean
  points: MonthlyTrendPoint[]
  data_quality_warnings: string[]
}

export interface ActivityCategoryBreakdownItem {
  activity_type: string
  scope: string
  kg_co2e: string
  t_co2e: string
  pct_of_total: string
  record_count: number
  activity_ids: string[]
}

export interface CategoryBreakdownResponse {
  org_id: string
  reporting_period_id?: string | null
  is_approved_baseline: boolean
  categories: ActivityCategoryBreakdownItem[]
  data_quality_warnings: string[]
}

export interface TopEmissionSourceItem {
  calculation_result_id: string
  activity_record_id: string
  activity_type: string
  supplier_name?: string | null
  scope: string
  scope3_category_number?: number | null
  factor_name?: string | null
  factor_version?: string | null
  evidence_file_id?: string | null
  source_locator?: string | null
  kg_co2e: string
  t_co2e: string
  pct_of_total: string
}

export interface TopEmissionSourcesResponse {
  org_id: string
  reporting_period_id?: string | null
  is_approved_baseline: boolean
  items: TopEmissionSourceItem[]
  total: number
  page: number
  size: number
  data_quality_warnings: string[]
}

export interface ReportingPeriodComparisonItem {
  reporting_period_id: string
  period_name: string
  start_date: string
  end_date: string
  duration_days: number
  is_approved_baseline: boolean
  consolidation_approach: string
  factor_set_version?: string | null
  total_t_co2e: string
  scope1_t_co2e: string
  scope2_t_co2e: string
  scope3_t_co2e: string
  completeness_pct: string
  unclassified_count: number
}

export interface ReportingPeriodComparisonResponse {
  org_id: string
  periods: ReportingPeriodComparisonItem[]
  comparison_warnings: string[]
}

export interface YearOnYearComparisonResponse {
  org_id: string
  baseline_available: boolean
  is_reliable: boolean
  current_period_id?: string | null
  current_period_name?: string | null
  previous_period_id?: string | null
  previous_period_name?: string | null
  current_emissions_t_co2e?: string | null
  previous_emissions_t_co2e?: string | null
  absolute_change_t_co2e?: string | null
  percentage_change?: string | null
  scope_changes: Array<{
    scope: string
    current_t_co2e: string
    previous_t_co2e: string
    absolute_change_t_co2e: string
    percentage_change?: string | null
  }>
  comparison_warnings: string[]
}

export interface IntensityMetricResultItem {
  id: string
  org_id: string
  reporting_period_id: string
  metric_name: string
  numerator_scope: string
  numerator_emissions_kg_co2e: string
  numerator_emissions_t_co2e: string
  denominator_value?: string | null
  denominator_unit: string
  result_kg_co2e_per_unit?: string | null
  result_t_co2e_per_unit?: string | null
  result_unit: string
  status: string
  status_reason?: string | null
  is_verified: boolean
  source_evidence_id?: string | null
  source_reference?: string | null
  methodology?: string | null
  created_at: string
}

export interface IntensityMetricsResponse {
  org_id: string
  reporting_period_id?: string | null
  metrics: IntensityMetricResultItem[]
  data_quality_warnings: string[]
}

export interface ReportArtifactMeta {
  id: string
  report_id: string
  file_type: 'pdf' | 'xlsx' | string
  file_name: string
  mime_type: string
  size_bytes: number
  file_checksum: string
  approval_status: string
  generated_at: string
}

export interface NarrativeCitationItem {
  section: string
  claim_summary: string
  ref_type: string
  ref_id: string
}

export interface ReportNarrativeResponse {
  id: string
  report_id: string
  snapshot_id: string
  report_version: number
  source_type: 'NEXUS_AI' | 'MANUAL' | string
  provider?: string | null
  model_used?: string | null
  validation_passed: boolean
  validation_issues: string[]
  sections: Record<string, string>
  citations: NarrativeCitationItem[]
  full_text: string
  created_at: string
}

export interface ReportVoiceSummaryResponse {
  id: string
  report_id: string
  narrative_id?: string | null
  report_version: number
  status: 'COMPLETED' | 'FAILED' | 'UNAVAILABLE' | string
  summary_text: string
  word_count: number
  provider: string
  voice_config: Record<string, string>
  audio_available: boolean
  audio_mime_type?: string | null
  audio_file_checksum?: string | null
  audio_size_bytes?: number | null
  actual_duration_seconds?: number | null
  error_message?: string | null
  created_at: string
}

export interface ReportSummaryItem {
  id: string
  org_id: string
  period_id: string
  worksheet_version_id?: string | null
  calculation_run_id?: string | null
  snapshot_id?: string | null
  report_version: number
  report_type: string
  status: string
  workflow_status: string
  generation_status: 'GENERATING' | 'COMPLETED' | 'FAILED' | string
  is_draft_label: boolean
  is_stale: boolean
  stale_reason?: string | null
  error_message?: string | null
  title: string
  total_emissions_t_co2e?: string | null
  has_pdf: boolean
  has_xlsx: boolean
  has_narrative: boolean
  has_voice_summary: boolean
  generated_at: string
  finalized_at?: string | null
}

export interface ReportDetailItem extends ReportSummaryItem {
  period_name?: string | null
  organization_name?: string | null
  snapshot_hash?: string | null
  artifacts: ReportArtifactMeta[]
  latest_narrative?: ReportNarrativeResponse | null
  latest_voice_summary?: ReportVoiceSummaryResponse | null
}

export interface ReportSnapshotResponse {
  id: string
  report_id: string
  org_id: string
  period_id: string
  worksheet_version_id?: string | null
  calculation_run_id?: string | null
  methodology_version: string
  snapshot_hash: string
  snapshot_data: Record<string, unknown>
  created_at: string
}
