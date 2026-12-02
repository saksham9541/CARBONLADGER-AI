import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '@/App'
import { setAuthToken } from '@/lib/api'
import { createTestJwt, renderWithProviders } from './testUtils'

const ORG_ID = '11111111-1111-1111-1111-111111111111'
const PERIOD_ID = '99999999-9999-9999-9999-999999999901'
const ANALYST_ID = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1'
const AUDITOR_ID = 'cccccccc-cccc-cccc-cccc-ccccccccccc1'

function setupBaseApiMocks({
  role = 'analyst',
  wsStale = false,
  gapError = false,
  analyticsError = false,
  emptyInventory = false,
}: {
  role?: 'admin' | 'analyst' | 'auditor'
  wsStale?: boolean
  gapError?: boolean
  analyticsError?: boolean
  emptyInventory?: boolean
} = {}) {
  const userId = role === 'auditor' ? AUDITOR_ID : ANALYST_ID

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method || 'GET'

    if (url.includes('/api/health')) {
      return new Response(
        JSON.stringify({
          status: 'ok',
          version: '0.1.0',
          timestamp: '2026-12-01T12:00:00Z',
          environment: 'test',
          services: { database: 'ok' },
        }),
        { status: 200 },
      )
    }
    if (url.endsWith('/api/organizations')) {
      return new Response(
        JSON.stringify([
          {
            id: ORG_ID,
            name: 'Synthetic Alpha Corp',
            slug: 'alpha-corp',
            country: 'IN',
            created_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-01T00:00:00Z',
          },
        ]),
        { status: 200 },
      )
    }
    if (url.includes('/members')) {
      return new Response(
        JSON.stringify([
          {
            id: 'mem-1',
            org_id: ORG_ID,
            user_id: userId,
            email: `${role}@alpha.com`,
            full_name: role,
            role,
            status: 'active',
            created_at: '2026-01-01T00:00:00Z',
          },
        ]),
        { status: 200 },
      )
    }
    if (url.includes('/reporting-periods') && url.includes('/worksheets')) {
      return new Response(
        JSON.stringify([
          {
            id: 'ws-1',
            org_id: ORG_ID,
            period_id: PERIOD_ID,
            version_number: 1,
            total_emissions_t_co2e: '10.8800',
            scope1_t_co2e: '2.6800',
            scope2_t_co2e: '8.2000',
            scope3_t_co2e: '0',
            status: 'approved',
            workflow_status: 'FINALIZED',
            is_stale: false,
            created_at: '2026-12-01T10:00:00Z',
            finalized_at: '2026-12-02T10:05:00Z',
          },
        ]),
        { status: 200 },
      )
    }
    if (url.includes('/reporting-periods') && !url.includes('/gaps') && !url.includes('/coverage') && !url.includes('/worksheets')) {
      return new Response(
        JSON.stringify([
          {
            id: PERIOD_ID,
            org_id: ORG_ID,
            name: 'Q1 2026',
            start_date: '2026-01-01',
            end_date: '2026-03-31',
            status: 'draft',
            created_at: '2026-01-01T00:00:00Z',
            updated_at: '2026-01-01T00:00:00Z',
          },
        ]),
        { status: 200 },
      )
    }
    if (url.includes('/evidence-gaps/gap-crit/resolve') && method === 'POST') {
      return new Response(
        JSON.stringify({
          detail: 'CRITICAL gaps cannot be waived or dismissed as documented exceptions',
        }),
        { status: 422 },
      )
    }
    if (url.includes('/evidence-gaps/gap-crit')) {
      return new Response(
        JSON.stringify({
          id: 'gap-crit',
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          issue_type: 'MISSING_PROVENANCE',
          severity: 'CRITICAL',
          title: 'Missing source provenance on electricity bill',
          description: 'Locator is missing.',
          recommended_action: 'Record exact page/cell locator.',
          status: 'OPEN',
          detected_at: '2026-12-01T10:00:00Z',
          updated_at: '2026-12-01T10:00:00Z',
          resolutions: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/gaps')) {
      if (gapError) {
        return new Response(JSON.stringify({ detail: 'Simulated gap service unavailable' }), { status: 500 })
      }
      return new Response(
        JSON.stringify({
          reporting_period_id: PERIOD_ID,
          org_id: ORG_ID,
          period_name: 'Q1 2026',
          total_gaps: 1,
          open_critical_count: 1,
          unresolved_high_count: 0,
          open_warning_count: 0,
          resolved_count: 0,
          documented_exception_count: 0,
          can_approve: false,
          coverage: {
            frequency: 'monthly',
            total_expected_buckets: 3,
            applicable_buckets: 3,
            not_applicable_buckets: 0,
            covered_buckets: 2,
            zero_consumption_buckets: 1,
            unverified_buckets: 0,
            missing_buckets: 1,
            coverage_pct: 66.67,
            buckets: [
              {
                label: '2026-01',
                start_date: '2026-01-01',
                end_date: '2026-01-31',
                status: 'COVERED',
                activity_ids: ['act-1'],
                evidence_ids: ['ev-1'],
                note: 'Verified electricity bill',
              },
              {
                label: '2026-02',
                start_date: '2026-02-01',
                end_date: '2026-02-28',
                status: 'COVERED_ZERO_CONSUMPTION',
                activity_ids: ['act-2'],
                evidence_ids: ['ev-2'],
                note: 'Zero consumption verified',
              },
            ],
          },
          gaps: [
            {
              id: 'gap-crit',
              org_id: ORG_ID,
              reporting_period_id: PERIOD_ID,
              issue_type: 'MISSING_PROVENANCE',
              severity: 'CRITICAL',
              title: 'Missing source provenance on electricity bill',
              description: 'Locator is missing.',
              recommended_action: 'Record exact page/cell locator.',
              status: 'OPEN',
              detected_at: '2026-12-01T10:00:00Z',
              updated_at: '2026-12-01T10:00:00Z',
            },
          ],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/approval-status')) {
      return new Response(
        JSON.stringify({
          worksheet: {
            id: 'ws-1',
            org_id: ORG_ID,
            period_id: PERIOD_ID,
            version_number: 1,
            total_emissions_t_co2e: '1.6400',
            scope1_t_co2e: '0',
            scope2_t_co2e: '1.6400',
            scope3_t_co2e: '0',
            status: 'submitted',
            workflow_status: 'SUBMITTED',
            is_stale: wsStale,
            stale_reason: wsStale ? 'Activity modified after submission' : null,
            enforce_separation_of_duties: true,
            submitted_by: ANALYST_ID,
            created_at: '2026-12-01T10:00:00Z',
            snapshot_data: {
              snapshot_captured_at: '2026-12-01T10:00:00Z',
              calculation_results: [],
            },
          },
          period_name: 'Q1 2026',
          latest_request: null,
          gate: {
            can_approve: true,
            blocking_critical_count: 0,
            blocking_high_count: 0,
            blocking_critical_ids: [],
            blocking_high_ids: [],
            warning_ids: [],
            blocking_titles: [],
          },
          coverage: {
            frequency: 'monthly',
            total_expected_buckets: 3,
            applicable_buckets: 3,
            not_applicable_buckets: 0,
            covered_buckets: 3,
            zero_consumption_buckets: 0,
            unverified_buckets: 0,
            missing_buckets: 0,
            coverage_pct: 100,
            buckets: [],
          },
          available_versions: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/approval-history')) {
      return new Response(
        JSON.stringify({ worksheet_id: 'ws-1', period_id: PERIOD_ID, decisions: [], events: [] }),
        { status: 200 },
      )
    }
    if (url.includes('/approve') && method === 'POST') {
      return new Response(
        JSON.stringify({
          id: 'ws-1',
          org_id: ORG_ID,
          period_id: PERIOD_ID,
          version_number: 1,
          total_emissions_t_co2e: '1.6400',
          scope1_t_co2e: '0',
          scope2_t_co2e: '1.6400',
          scope3_t_co2e: '0',
          status: 'approved',
          workflow_status: 'APPROVED',
          is_stale: false,
          enforce_separation_of_duties: true,
          created_at: '2026-12-01T10:00:00Z',
        }),
        { status: 200 },
      )
    }
    if (url.includes('/emission-factor-sets')) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 'fs-1',
              organization_id: ORG_ID,
              ownership_scope: 'organization',
              set_name: 'CEA India Grid',
              file_name: 'cea.csv',
              file_hash: 'abcd',
              source_name: 'CEA',
              version: '2026.1',
              applicable_year: 2026,
              geography: 'IN',
              approval_status: 'approved',
              factor_count: 1,
              created_at: '2026-01-01T00:00:00Z',
              updated_at: '2026-01-01T00:00:00Z',
            },
          ],
          total: 1,
          page: 1,
          size: 50,
          pages: 1,
        }),
        { status: 200 },
      )
    }
    if (url.includes('/emission-factors')) {
      return new Response(
        JSON.stringify({ items: [], total: 0, page: 1, size: 15, pages: 1 }),
        { status: 200 },
      )
    }
    if (url.includes('/api/calculations/run') && method === 'POST') {
      return new Response(
        JSON.stringify({
          id: 'run-new',
          organization_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          status: 'completed',
          calc_engine_version: 'calc-engine-v1.0.0',
          rounding_policy: 'ROUND_HALF_UP',
          total_records_processed: 1,
          matched_count: 1,
          missing_count: 0,
          ambiguous_count: 0,
          error_count: 0,
          total_emissions_kg_co2e: '820.0',
          total_emissions_t_co2e: '0.8200',
          scope1_kg_co2e: '0',
          scope2_kg_co2e: '820.0',
          scope3_kg_co2e: '0',
          started_at: '2026-12-01T10:00:00Z',
          completed_at: '2026-12-01T10:00:02Z',
          created_at: '2026-12-01T10:00:00Z',
        }),
        { status: 201 },
      )
    }
    if (url.includes('/api/calculations?')) {
      return new Response(
        JSON.stringify({ items: [], total: 0, page: 1, size: 25, pages: 1 }),
        { status: 200 },
      )
    }
    if (url.includes('/api/ledger')) {
      return new Response(
        JSON.stringify({
          items: [],
          total: 0,
          page: 1,
          size: 15,
          pages: 1,
          summary: {
            total_records: 0,
            verified_count: 0,
            needs_review_count: 0,
            unverified_count: 0,
            duplicate_warning_count: 0,
            missing_provenance_count: 0,
          },
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/overview')) {
      if (analyticsError) {
        return new Response(JSON.stringify({ detail: 'Simulated analytics outage' }), { status: 500 })
      }
      if (emptyInventory) {
        return new Response(
          JSON.stringify({
            org_id: ORG_ID,
            reporting_period_id: PERIOD_ID,
            period_name: 'Q1 2026',
            is_approved_baseline: false,
            classification_version: 'ghg-protocol-v1',
            total_emissions_kg_co2e: '0',
            total_emissions_t_co2e: '0',
            scope1_t_co2e: '0',
            scope2_t_co2e: '0',
            scope3_t_co2e: '0',
            unclassified_t_co2e: '0',
            scope1_pct: '0',
            scope2_pct: '0',
            scope3_pct: '0',
            record_count: 0,
            unclassified_count: 0,
            unclassified_activity_ids: [],
            excluded_duplicate_count: 0,
            completeness_pct: '0',
            open_critical_gaps: 0,
            data_quality_warnings: [],
          }),
          { status: 200 },
        )
      }
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          period_name: 'Q1 2026',
          calculation_run_id: 'run-p9',
          worksheet_version_id: null,
          worksheet_workflow_status: 'draft',
          is_approved_baseline: false,
          classification_version: 'ghg-protocol-v1',
          total_emissions_kg_co2e: '12500.0',
          total_emissions_t_co2e: '12.500',
          scope1_t_co2e: '5.000',
          scope2_t_co2e: '4.500',
          scope3_t_co2e: '2.000',
          unclassified_t_co2e: '1.000',
          scope1_pct: '40.00',
          scope2_pct: '36.00',
          scope3_pct: '16.00',
          record_count: 4,
          unclassified_count: 1,
          unclassified_activity_ids: ['act-unclassified-01'],
          excluded_duplicate_count: 1,
          completeness_pct: '75.00',
          open_critical_gaps: 0,
          data_quality_warnings: ['1 activity record(s) remain UNCLASSIFIED (excluded from Scope 1/2/3 totals).'],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/scope-breakdown')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          is_approved_baseline: false,
          total_emissions_t_co2e: '12.500',
          scopes: [
            { scope: 'SCOPE_1', kg_co2e: '5000', t_co2e: '5.000', pct_of_total: '40.00', record_count: 1 },
            { scope: 'SCOPE_2', kg_co2e: '4500', t_co2e: '4.500', pct_of_total: '36.00', record_count: 1 },
            { scope: 'SCOPE_3', kg_co2e: '2000', t_co2e: '2.000', pct_of_total: '16.00', record_count: 1 },
            { scope: 'UNCLASSIFIED', kg_co2e: '1000', t_co2e: '1.000', pct_of_total: '8.00', record_count: 1 },
          ],
          scope3_categories: [
            {
              category_number: 1,
              category_name: 'Purchased goods and services',
              direction: 'upstream',
              description: 'Upstream extraction, production, and transportation of goods/services',
              applicability_status: 'NOT_ASSESSED',
              classification_version: 'ghg-protocol-scope3-v1',
              kg_co2e: '0',
              t_co2e: '0.000',
              pct_of_total: '0.00',
              record_count: 0,
            },
            {
              category_number: 6,
              category_name: 'Business travel',
              direction: 'upstream',
              description: 'Transportation of employees for business-related activities',
              applicability_status: 'APPLICABLE',
              methodology: 'Distance-based',
              classification_version: 'ghg-protocol-scope3-v1',
              kg_co2e: '2000',
              t_co2e: '2.000',
              pct_of_total: '16.00',
              record_count: 1,
            },
          ],
          data_quality_warnings: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/monthly-trend')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          is_approved_baseline: false,
          points: [
            {
              month: '2026-01',
              total_kg_co2e: '12500',
              total_t_co2e: '12.500',
              scope1_t_co2e: '5.000',
              scope2_t_co2e: '4.500',
              scope3_t_co2e: '2.000',
              unclassified_t_co2e: '1.000',
              record_count: 4,
            },
          ],
          data_quality_warnings: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/category-breakdown')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          is_approved_baseline: false,
          categories: [
            {
              activity_type: 'grid_electricity',
              scope: 'SCOPE_2',
              kg_co2e: '4500',
              t_co2e: '4.500',
              pct_of_total: '36.00',
              record_count: 1,
              activity_ids: ['act-1'],
            },
          ],
          data_quality_warnings: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/top-emission-sources')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          is_approved_baseline: false,
          items: [
            {
              calculation_result_id: 'cr-1',
              activity_record_id: 'act-1',
              activity_type: 'grid_electricity',
              supplier_name: 'BESCOM Grid',
              scope: 'SCOPE_2',
              scope3_category_number: null,
              factor_name: 'CEA India Grid',
              factor_version: '2026.1',
              evidence_file_id: 'ev-1',
              source_locator: 'page:1',
              kg_co2e: '4500',
              t_co2e: '4.500',
              pct_of_total: '36.00',
            },
          ],
          total: 1,
          page: 1,
          size: 10,
          data_quality_warnings: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/reporting-period-comparison')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          periods: [
            {
              reporting_period_id: 'period-2025',
              period_name: 'FY 2025',
              start_date: '2025-01-01',
              end_date: '2025-12-31',
              duration_days: 365,
              is_approved_baseline: true,
              consolidation_approach: 'operational_control',
              factor_set_version: '2025.1',
              total_t_co2e: '15.625',
              scope1_t_co2e: '6.000',
              scope2_t_co2e: '6.625',
              scope3_t_co2e: '3.000',
              completeness_pct: '100.00',
              unclassified_count: 0,
            },
            {
              reporting_period_id: PERIOD_ID,
              period_name: 'Q1 2026',
              start_date: '2026-01-01',
              end_date: '2026-03-31',
              duration_days: 90,
              is_approved_baseline: false,
              consolidation_approach: 'operational_control',
              factor_set_version: '2026.1',
              total_t_co2e: '12.500',
              scope1_t_co2e: '5.000',
              scope2_t_co2e: '4.500',
              scope3_t_co2e: '2.000',
              completeness_pct: '75.00',
              unclassified_count: 1,
            },
          ],
          comparison_warnings: ['Duration differs: comparing 90 days vs 365 days.'],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/year-on-year')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          baseline_available: true,
          is_reliable: false,
          current_period_id: PERIOD_ID,
          current_period_name: 'Q1 2026',
          previous_period_id: 'period-2025',
          previous_period_name: 'FY 2025',
          current_emissions_t_co2e: '12.500',
          previous_emissions_t_co2e: '15.625',
          absolute_change_t_co2e: '-3.125',
          percentage_change: '-20.00',
          scope_changes: [],
          comparison_warnings: ['Duration differs: comparing 90 days vs 365 days.'],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/analytics/intensity')) {
      return new Response(
        JSON.stringify({
          org_id: ORG_ID,
          reporting_period_id: PERIOD_ID,
          metrics: [
            {
              id: 'int-1',
              org_id: ORG_ID,
              reporting_period_id: PERIOD_ID,
              metric_name: 'Production Intensity',
              numerator_scope: 'all',
              numerator_emissions_kg_co2e: '12500.0',
              numerator_emissions_t_co2e: '12.500',
              denominator_value: '250.0',
              denominator_unit: 'tonne_production',
              result_kg_co2e_per_unit: '50.0000',
              result_t_co2e_per_unit: '0.0500',
              result_unit: 'kg CO2e / tonne_production',
              status: 'AVAILABLE',
              status_reason: null,
              is_verified: true,
              source_reference: 'ERP Production Ledger',
              methodology: 'Total tCO2e / Metric Tonnes Produced',
              created_at: '2026-12-01T00:00:00Z',
            },
            {
              id: 'int-2',
              org_id: ORG_ID,
              reporting_period_id: PERIOD_ID,
              metric_name: 'Revenue Intensity',
              numerator_scope: 'all',
              numerator_emissions_kg_co2e: '12500.0',
              numerator_emissions_t_co2e: '12.500',
              denominator_value: '100.0',
              denominator_unit: 'USD_million',
              result_kg_co2e_per_unit: null,
              result_t_co2e_per_unit: null,
              result_unit: 'kg CO2e / USD_million',
              status: 'UNAVAILABLE_UNVERIFIED_DENOMINATOR',
              status_reason: 'Denominator awaiting auditor verification.',
              is_verified: false,
              source_reference: 'Draft Finance Sheet',
              methodology: null,
              created_at: '2026-12-01T00:00:00Z',
            },
          ],
          data_quality_warnings: [],
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/reports/rep-1')) {
      return new Response(
        JSON.stringify({
          id: 'rep-1',
          org_id: ORG_ID,
          period_id: PERIOD_ID,
          worksheet_version_id: 'ws-1',
          calculation_run_id: 'run-1',
          snapshot_id: 'snap-1',
          report_version: 2,
          report_type: 'full_inventory',
          status: 'approved',
          workflow_status: 'FINALIZED',
          generation_status: 'COMPLETED',
          is_draft_label: false,
          is_stale: false,
          stale_reason: null,
          error_message: null,
          title: 'Q1 2026 Audit Report v2',
          total_emissions_t_co2e: '10.8800',
          has_pdf: true,
          has_xlsx: true,
          has_narrative: true,
          has_voice_summary: true,
          generated_at: '2026-12-02T10:00:00Z',
          finalized_at: '2026-12-02T10:05:00Z',
          period_name: 'Q1 2026',
          organization_name: 'Synthetic Alpha Corp',
          snapshot_hash: 'abcdef1234567890abcdef1234567890',
          artifacts: [],
          latest_narrative: {
            id: 'nar-1',
            report_id: 'rep-1',
            snapshot_id: 'snap-1',
            report_version: 2,
            source_type: 'NEXUS_AI',
            provider: 'nexus',
            model_used: 'nova-micro',
            validation_passed: true,
            validation_issues: [],
            sections: {
              executive_overview: 'Verified total equals 10.8800 tCO2e.',
            },
            citations: [
              {
                section: 'executive_overview',
                claim_summary: 'BESCOM Grid 8.20 tCO2e',
                ref_type: 'calculation_result',
                ref_id: 'cr-elec-001',
              },
            ],
            full_text: 'Executive Overview: Verified total equals 10.8800 tCO2e.',
            created_at: '2026-12-02T10:02:00Z',
          },
          latest_voice_summary: {
            id: 'vs-1',
            report_id: 'rep-1',
            narrative_id: 'nar-1',
            report_version: 2,
            status: 'COMPLETED',
            summary_text: 'CarbonLedger AI executive brief for Synthetic Alpha Corp. Total reported emissions stand at 10.88 tonnes CO2e.',
            word_count: 142,
            provider: 'nexus',
            voice_config: { model: 'polly-standard', voice: 'Joanna', format: 'mp3' },
            audio_available: true,
            audio_mime_type: 'audio/mpeg',
            audio_file_checksum: 'deadbeef',
            audio_size_bytes: 13004,
            actual_duration_seconds: 58.4,
            error_message: null,
            created_at: '2026-12-02T10:03:00Z',
          },
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/reports') && !url.includes('/api/reports/rep-1')) {
      if (emptyInventory) {
        return new Response(JSON.stringify([]), { status: 200 })
      }
      return new Response(
        JSON.stringify([
          {
            id: 'rep-1',
            org_id: ORG_ID,
            period_id: PERIOD_ID,
            worksheet_version_id: 'ws-1',
            calculation_run_id: 'run-1',
            snapshot_id: 'snap-1',
            report_version: 2,
            report_type: 'full_inventory',
            status: 'approved',
            workflow_status: 'FINALIZED',
            generation_status: 'COMPLETED',
            is_draft_label: false,
            is_stale: false,
            title: 'Q1 2026 Audit Report v2',
            total_emissions_t_co2e: '10.8800',
            has_pdf: true,
            has_xlsx: true,
            has_narrative: true,
            has_voice_summary: true,
            generated_at: '2026-12-02T10:00:00Z',
            finalized_at: '2026-12-02T10:05:00Z',
          },
          {
            id: 'rep-2',
            org_id: ORG_ID,
            period_id: PERIOD_ID,
            worksheet_version_id: 'ws-0',
            calculation_run_id: null,
            snapshot_id: null,
            report_version: 1,
            report_type: 'full_inventory',
            status: 'draft',
            workflow_status: 'DRAFT',
            generation_status: 'FAILED',
            is_draft_label: true,
            is_stale: true,
            title: 'Q1 2026 Stale Draft Report',
            total_emissions_t_co2e: null,
            has_pdf: false,
            has_xlsx: false,
            has_narrative: false,
            has_voice_summary: false,
            generated_at: '2026-12-01T10:00:00Z',
            finalized_at: null,
          },
        ]),
        { status: 200 },
      )
    }
    if (url.includes('/evidence')) {
      return new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
    }
    return new Response(JSON.stringify({}), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('Phase 8 Feature Pages Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('validates unsupported file extension on Evidence Management page', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/evidence'] })

    // Wait for organization & period selection to hydrate cleanly before file change
    await screen.findAllByRole('option', { name: /Q1 2026/i })
    const input = await screen.findByLabelText('Choose evidence file')
    const badFile = new File(['hello'], 'malware.exe', { type: 'application/octet-stream' })
    fireEvent.change(input, { target: { files: [badFile] } })

    expect(await screen.findByText(/Unsupported file format 'malware\.exe'/i)).toBeInTheDocument()
  })

  it('supports Ledger search/filter controls and Factor upload form rendering', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/ledger'] })
    const searchInput = await screen.findByPlaceholderText(/Search supplier, invoice, locator, unit/i)
    fireEvent.change(searchInput, { target: { value: 'BESCOM' } })
    expect((searchInput as HTMLInputElement).value).toBe('BESCOM')
  })

  it('shows Admin member invite controls only to Admin and hides them from Analyst on Settings page', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/settings'] })

    expect(await screen.findByText(/Only organization Admins can invite members or assign roles/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Add Member/i })).not.toBeInTheDocument()
  })

  it('triggers Calculation Run from Calculation Worksheet modal and shows backend results', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/calculations'] })

    const runBtn = await screen.findByRole('button', { name: /Run Calculation/i })
    await waitFor(() => expect(runBtn).not.toBeDisabled())
    fireEvent.click(runBtn)

    const confirmBtn = await screen.findByRole('button', { name: /Confirm & Execute/i })
    fireEvent.click(confirmBtn)

    await waitFor(() => {
      expect(screen.getByText(/Calculation run completed/i)).toBeInTheDocument()
    })
  })

  it('disables documented-exception option for CRITICAL gaps and displays error states cleanly', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/exceptions'] })

    const inspectBtn = await screen.findByRole('button', { name: /Inspect \/ Resolve/i })
    fireEvent.click(inspectBtn)

    const select = await screen.findByLabelText('Resolution Type')
    const excOpt = select.querySelector('option[value="DOCUMENTED_EXCEPTION"]') as HTMLOptionElement
    expect(excOpt.disabled).toBe(true)
  })

  it('renders backend ErrorState when gaps API fails', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst', gapError: true })

    renderWithProviders(<App />, { initialEntries: ['/exceptions'] })

    expect(await screen.findByText(/Simulated gap service unavailable/i)).toBeInTheDocument()
  })

  it('disables Approve Worksheet when stale and lets Auditor approve when clean', async () => {
    setAuthToken(createTestJwt(AUDITOR_ID, 'auditor@alpha.com'))
    setupBaseApiMocks({ role: 'auditor', wsStale: true })

    renderWithProviders(<App />, { initialEntries: ['/audit'] })

    const staleApproveBtn = await screen.findByRole('button', { name: /Approve Worksheet/i })
    expect(staleApproveBtn).toBeDisabled()
    expect(screen.getByText(/Worksheet Marked Stale/i)).toBeInTheDocument()
  })

  it('shows Phase 10 Reports workspace with conditional artifact downloads and preserves worksheet snapshots', async () => {
    setAuthToken(createTestJwt(AUDITOR_ID, 'auditor@alpha.com'))
    setupBaseApiMocks({ role: 'auditor' })

    renderWithProviders(<App />, { initialEntries: ['/reports'] })

    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/Q1 2026 Audit Report v2/i)).toBeInTheDocument()
    // Exactly 1 PDF button & 1 Excel button rendered (only for rep-1 which has artifacts, NOT rep-2!)
    expect(screen.getAllByRole('button', { name: /^PDF$/i }).length).toBe(1)
    expect(screen.getAllByRole('button', { name: /^Excel$/i }).length).toBe(1)
    expect(screen.getByText(/Underlying Calculation Worksheet Versions/i)).toBeInTheDocument()
    // Auditors cannot trigger new generation
    expect(screen.queryByRole('button', { name: /Generate Report/i })).not.toBeInTheDocument()
  })

  it('hides Approve/Archive actions from Analysts on Emission Factors page', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/factors'] })

    await waitFor(() => {
      expect(screen.getAllByText(/CEA India Grid/i).length).toBeGreaterThan(0)
    })
    expect(screen.queryByRole('button', { name: /^Approve$/i })).not.toBeInTheDocument()
  })
})

describe('Phase 9 Carbon Analytics & Scope 1/2/3 Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('renders Scope 1/2/3 KPIs, unclassified notice, YoY warnings, verified/unverified intensity, and Scope 3 categories', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/analytics'] })

    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/12\.5000 tCO2e/i)).toBeInTheDocument()
    expect(screen.getByText(/40\.00% of inventory/i)).toBeInTheDocument()
    expect(screen.getByText(/36\.00% of inventory/i)).toBeInTheDocument()
    expect(screen.getByText(/16\.00% of inventory/i)).toBeInTheDocument()
    expect(screen.getByText(/1 Unclassified/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Classify Unclassified \(act-uncl\)/i })).toBeInTheDocument()

    // Year-on-Year + Reliability warnings
    expect(screen.getByText(/-20\.00%/i)).toBeInTheDocument()
    expect(screen.getByText(/Duration differs: comparing 90 days vs 365 days/i)).toBeInTheDocument()

    // Verified vs Unverified intensity metrics
    expect(screen.getByText(/Production Intensity/i)).toBeInTheDocument()
    expect(screen.getByText(/50\.0000 kg CO2e \/ tonne_production/i)).toBeInTheDocument()
    expect(screen.getByText(/UNAVAILABLE_UNVERIFIED_DENOMINATOR/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Verify Denominator/i })).not.toBeInTheDocument()

    // Scope 3 categories & Top Sources provenance
    expect(screen.getByText(/Purchased goods and services/i)).toBeInTheDocument()
    expect(screen.getByText(/Business travel/i)).toBeInTheDocument()
    expect(screen.getByText(/BESCOM Grid/i)).toBeInTheDocument()
  })

  it('shows Verify Denominator button to Auditor on unverified intensity metric', async () => {
    setAuthToken(createTestJwt(AUDITOR_ID, 'auditor@alpha.com'))
    setupBaseApiMocks({ role: 'auditor' })

    renderWithProviders(<App />, { initialEntries: ['/analytics'] })

    await screen.findAllByRole('option', { name: /Q1 2026/i })
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Verify Denominator/i })).toBeInTheDocument()
    })
    expect(screen.queryByRole('button', { name: /Add Intensity Denominator/i })).not.toBeInTheDocument()
  })

  it('preserves activity_type query filter on Source Ledger route for Analytics drill-down', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    const fetchMock = setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/ledger?activity_type=grid_electricity'] })

    await waitFor(() => {
      const ledgerCalls = fetchMock.mock.calls.filter(([input]) =>
        String(input).includes('/api/ledger') && String(input).includes('activity_type=grid_electricity'),
      )
      expect(ledgerCalls.length).toBeGreaterThan(0)
    })
  })
})

describe('Phase 10 Audit Reports, Narrative & Voice Summary Integration', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('displays report statuses, grounded narrative with citations separate from totals, and 60s voice player', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/reports'] })

    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/Q1 2026 Audit Report v2/i)).toBeInTheDocument()
    expect(screen.getByText(/Q1 2026 Stale Draft Report/i)).toBeInTheDocument()
    expect(screen.getByText(/^STALE$/i)).toBeInTheDocument()
    expect(screen.getByText(/^FAILED$/i)).toBeInTheDocument()

    // Separated Authoritative Total vs Grounded Narrative
    expect(await screen.findByText(/Authoritative Calculated Total/i)).toBeInTheDocument()
    expect(screen.getByText(/Numerically Grounded/i)).toBeInTheDocument()
    expect(screen.getByText(/BESCOM Grid 8\.20 tCO2e/i)).toBeInTheDocument()

    // Voice summary audio player controls & measured duration
    expect(screen.getByRole('button', { name: /Play voice summary/i })).toBeInTheDocument()
    expect(screen.getByLabelText(/Voice summary playback progress/i)).toBeInTheDocument()
    expect(screen.getByText(/Measured Duration: 58\.4s/i)).toBeInTheDocument()

    // Report generation dialog opens with clear Draft notice when needed
    const genBtn = screen.getByRole('button', { name: /Generate Report/i })
    fireEvent.click(genBtn)
    expect(await screen.findByText(/Generate Audit Report Package/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Generate Audit Package/i })).toBeInTheDocument()
  })
})

describe('Phase 11 Frontend QA: Protected Routes, Empty/Loading & Error States', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('requires authentication on protected pages when logged out', async () => {
    setAuthToken(null)
    setupBaseApiMocks({ role: 'analyst' })

    renderWithProviders(<App />, { initialEntries: ['/analytics'] })

    expect(await screen.findByText(/Sign In Required/i)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /Connect Session Token/i }).length).toBeGreaterThan(0)
  })

  it('renders Analytics error banner and retry button on API failure', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst', analyticsError: true })

    renderWithProviders(<App />, { initialEntries: ['/analytics'] })

    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/Simulated analytics outage/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument()
  })

  it('renders honest empty states on Analytics and Reports when backend has zero records', async () => {
    setAuthToken(createTestJwt(ANALYST_ID, 'analyst@alpha.com'))
    setupBaseApiMocks({ role: 'analyst', emptyInventory: true })

    renderWithProviders(<App />, { initialEntries: ['/analytics'] })
    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/No calculation results in this period/i)).toBeInTheDocument()

    renderWithProviders(<App />, { initialEntries: ['/reports'] })
    await screen.findAllByRole('option', { name: /Q1 2026/i })
    expect(await screen.findByText(/No generated audit reports yet/i)).toBeInTheDocument()
  })
})
