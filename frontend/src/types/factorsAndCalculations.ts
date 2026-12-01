export interface FactorPreview {
  file_name: string
  file_hash: string
  headers: string[]
  total_rows: number
  sample_rows: Record<string, unknown>[]
  suggested_mapping: Record<string, string | null>
}

export interface EmissionFactorSet {
  id: string
  organization_id?: string | null
  ownership_scope: string
  set_name: string
  file_name: string
  file_hash: string
  source_name: string
  source_reference?: string | null
  version: string
  applicable_year: number
  geography: string
  effective_from?: string | null
  effective_to?: string | null
  approval_status: string
  column_mapping?: Record<string, string> | null
  validation_errors?: Array<Record<string, unknown>> | null
  parent_set_id?: string | null
  created_by?: string | null
  approved_by?: string | null
  approved_at?: string | null
  archived_by?: string | null
  archived_at?: string | null
  factor_count: number
  created_at: string
  updated_at: string
}

export interface EmissionFactor {
  id: string
  organization_id?: string | null
  factor_set_id?: string | null
  ownership_scope: string
  factor_id: string
  factor_name: string
  activity_type: string
  activity_unit: string
  factor_value: string
  factor_unit: string
  gas_type: string
  scope: string
  geography: string
  applicable_year: number
  effective_from?: string | null
  effective_to?: string | null
  source_name: string
  source_reference?: string | null
  methodology?: string | null
  version: string
  approval_status: string
  gwp_methodology?: string | null
  allows_negative: boolean
  is_active: boolean
  created_at: string
}

export interface FactorApprovalRecord {
  id: string
  factor_set_id?: string | null
  approved_by: string
  approved_by_email?: string | null
  decision: string
  action: string
  comments?: string | null
  approved_at: string
}

export interface EmissionFactorSetDetail {
  factor_set: EmissionFactorSet
  factors: EmissionFactor[]
  approvals: FactorApprovalRecord[]
}

export interface CalculationRun {
  id: string
  organization_id: string
  reporting_period_id?: string | null
  factor_set_id?: string | null
  factor_set_version?: string | null
  status: string
  calc_engine_version: string
  rounding_policy: string
  total_records_processed: number
  matched_count: number
  missing_count: number
  ambiguous_count: number
  error_count: number
  total_emissions_kg_co2e: string
  total_emissions_t_co2e: string
  scope1_kg_co2e: string
  scope2_kg_co2e: string
  scope3_kg_co2e: string
  triggered_by?: string | null
  started_at: string
  completed_at?: string | null
  error_summary?: string | null
  created_at: string
}

export interface CandidateFactor {
  id: string
  factor_set_id?: string | null
  factor_id: string
  factor_name: string
  activity_type: string
  factor_value: string
  factor_unit: string
  scope: string
  geography: string
  applicable_year: number
  source_name: string
  version: string
  approval_status: string
}

export interface CalculationResultItem {
  id: string
  organization_id: string
  reporting_period_id?: string | null
  run_id: string
  activity_record_id: string
  activity_type?: string | null
  activity_description?: string | null
  original_quantity?: string | null
  original_unit?: string | null
  emission_factor_id?: string | null
  factor_set_id?: string | null
  factor_version?: string | null
  factor_name?: string | null
  factor_source?: string | null
  activity_quantity?: string | null
  activity_unit?: string | null
  emission_factor_value?: string | null
  emission_factor_unit?: string | null
  formula?: string | null
  unrounded_emissions?: string | null
  rounded_emissions?: string | null
  emissions_t_co2e?: string | null
  result_unit: string
  scope?: string | null
  calculation_status: string
  match_outcome: string
  candidate_factor_ids?: CandidateFactor[] | null
  warnings?: string[] | null
  gas_breakdown?: Record<string, unknown> | null
  is_manual_factor_override: boolean
  override_reason?: string | null
  is_stale: boolean
  stale_reason?: string | null
  evidence_file_id?: string | null
  source_locator?: string | null
  normalization_rule_id?: string | null
  calc_engine_version: string
  created_at: string
}

export interface CalculationLogItem {
  id: string
  run_id: string
  activity_record_id?: string | null
  emission_factor_id?: string | null
  level: string
  match_outcome: string
  formula_version: string
  message: string
  created_at: string
}

export interface ReportingPeriodItem {
  id: string
  org_id: string
  name: string
  start_date: string
  end_date: string
  status: string
}
