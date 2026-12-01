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
