export interface DuplicateWarningItem {
  warning_type: string
  severity: string
  message: string
  conflicting_record_id?: string | null
  conflicting_file_id?: string | null
}

export interface ConversionLog {
  id: string
  org_id: string
  activity_record_id: string
  input_quantity: string
  input_unit: string
  output_quantity?: string | null
  output_unit?: string | null
  conversion_factor?: string | null
  formula?: string | null
  rule_id: string
  rule_version: string
  dimension?: string | null
  status: string
  error_message?: string | null
  created_by?: string | null
  created_at: string
}

export interface ActivityRevision {
  id: string
  org_id: string
  activity_record_id: string
  revision_number: number
  field_changed: string
  previous_value?: string | null
  previous_unit?: string | null
  new_value?: string | null
  new_unit?: string | null
  previous_normalized_value?: string | null
  previous_normalized_unit?: string | null
  new_normalized_value?: string | null
  new_normalized_unit?: string | null
  previous_data?: Record<string, unknown> | null
  new_data?: Record<string, unknown> | null
  reason: string
  corrected_by: string
  corrected_by_email?: string | null
  created_at: string
}

export interface ActivityLedgerItem {
  id: string
  organization_id: string
  evidence_file_id?: string | null
  reporting_period_id?: string | null
  facility_id?: string | null
  extraction_job_id?: string | null
  activity_type: string
  evidence_type: string
  supplier_name?: string | null
  invoice_number?: string | null

  original_quantity?: string | null
  original_unit?: string | null
  is_corrected: boolean
  corrected_quantity?: string | null
  corrected_unit?: string | null
  effective_quantity?: string | null
  effective_unit?: string | null

  normalized_quantity?: string | null
  normalized_unit?: string | null

  date_start?: string | null
  date_end?: string | null

  source_locator?: string | null
  source_locator_status: string
  source_text?: string | null
  evidence_reference?: string | null
  source_filename?: string | null
  source_file_hash?: string | null
  source_file_type?: string | null

  extraction_model?: string | null
  extraction_status: string
  confidence?: string | null

  status: string
  verification_status: string
  verified_by?: string | null
  verified_at?: string | null
  verification_notes?: string | null

  has_duplicate_warning: boolean
  duplicate_review_status: string
  duplicate_warnings: DuplicateWarningItem[]

  latest_conversion?: ConversionLog | null
  revision_count: number
  notes?: string | null
  created_at: string
  updated_at: string
}

export interface LedgerSummary {
  total_records: number
  verified_count: number
  pending_count: number
  needs_review_count: number
  rejected_count: number
  duplicate_warning_count: number
  missing_provenance_count: number
  corrected_count: number
}

export interface LedgerResponse {
  items: ActivityLedgerItem[]
  total: number
  page: number
  size: number
  pages: number
  summary: LedgerSummary
}

export interface ParsedLocatorDetail {
  modality?: string | null
  page_number?: number | null
  bounding_box?: number[] | null
  filename?: string | null
  worksheet?: string | null
  cell_coordinate?: string | null
  row_number?: number | null
  timestamp_range?: string | null
  image_identifier?: string | null
  missing_fields: string[]
}

export interface ActivitySourceProvenance {
  activity_record_id: string
  organization_id: string
  evidence_file_id?: string | null
  has_source_file: boolean
  file_exists_in_storage: boolean
  original_filename?: string | null
  file_type?: string | null
  mime_type?: string | null
  file_hash_sha256?: string | null
  size_bytes?: number | null
  uploaded_at?: string | null
  source_locator?: string | null
  source_locator_status: string
  source_text?: string | null
  evidence_reference?: string | null
  parsed_locator: ParsedLocatorDetail
  extraction_job_id?: string | null
  extraction_model?: string | null
  extraction_status: string
  extraction_confidence?: string | null
  preview_url?: string | null
  download_url?: string | null
}

export interface OrganizationItem {
  id: string
  name: string
  slug: string
  country: string
}
