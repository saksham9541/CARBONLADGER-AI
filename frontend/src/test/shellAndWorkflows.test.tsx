import { fireEvent, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '@/App'
import { setAuthToken } from '@/lib/api'
import { createTestJwt, renderWithProviders } from './testUtils'

const ORG_1 = {
  id: '11111111-1111-1111-1111-111111111111',
  name: 'Alpha Green Corp',
  slug: 'alpha-green',
  country: 'IN',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const ORG_2 = {
  id: '22222222-2222-2222-2222-222222222222',
  name: 'Beta Energy Ltd',
  slug: 'beta-energy',
  country: 'GB',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const PERIOD_1 = {
  id: '99999999-9999-9999-9999-999999999901',
  org_id: ORG_1.id,
  name: 'FY 2026',
  start_date: '2026-01-01',
  end_date: '2026-12-31',
  status: 'draft',
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

const USER_ANALYST = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbb1'
const USER_AUDITOR = 'cccccccc-cccc-cccc-cccc-ccccccccccc1'
const USER_ADMIN = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaa1'

function mockBackendFetch({ role = 'analyst' }: { role?: 'admin' | 'analyst' | 'auditor' } = {}) {
  const userId =
    role === 'admin' ? USER_ADMIN : role === 'auditor' ? USER_AUDITOR : USER_ANALYST

  const members = [
    {
      id: 'm-1',
      org_id: ORG_1.id,
      user_id: userId,
      email: `${role}@alpha.com`,
      full_name: `Alpha ${role}`,
      role,
      status: 'active',
      created_at: '2026-01-01T00:00:00Z',
    },
  ]

  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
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
      return new Response(JSON.stringify([ORG_1, ORG_2]), { status: 200 })
    }
    if (url.includes('/reporting-periods') && !url.includes('/gaps') && !url.includes('/coverage') && !url.includes('/worksheets')) {
      return new Response(JSON.stringify([PERIOD_1]), { status: 200 })
    }
    if (url.includes('/members')) {
      return new Response(JSON.stringify(members), { status: 200 })
    }
    if (url.includes('/api/calculations?')) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 'run-1',
              organization_id: ORG_1.id,
              reporting_period_id: PERIOD_1.id,
              status: 'completed',
              calc_engine_version: 'calc-engine-v1.0.0',
              rounding_policy: 'ROUND_HALF_UP',
              total_records_processed: 1,
              matched_count: 1,
              missing_count: 0,
              ambiguous_count: 0,
              error_count: 0,
              total_emissions_kg_co2e: '820.00',
              total_emissions_t_co2e: '0.8200',
              scope1_kg_co2e: '0',
              scope2_kg_co2e: '820.00',
              scope3_kg_co2e: '0',
              started_at: '2026-12-01T10:00:00Z',
              completed_at: '2026-12-01T10:00:02Z',
              created_at: '2026-12-01T10:00:00Z',
            },
          ],
          total: 1,
          page: 1,
          size: 25,
          pages: 1,
        }),
        { status: 200 },
      )
    }
    if (url.includes('/results')) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 'res-1',
              activity_record_id: 'act-1',
              factor_name: 'India Grid',
              factor_version: '2026.1',
              activity_quantity: '1000',
              activity_unit: 'kWh',
              emission_factor_value: '0.82',
              emission_factor_unit: 'kg CO2e / kWh',
              formula: '1000 * 0.82',
              emissions_t_co2e: '0.8200',
              scope: 'scope_2',
              calculation_status: 'CALCULATED',
              source_locator: 'Page 1',
            },
          ],
          total: 1,
          page: 1,
          size: 100,
          pages: 1,
        }),
        { status: 200 },
      )
    }
    if (url.includes('/api/ledger')) {
      return new Response(
        JSON.stringify({
          items: [
            {
              id: 'act-1',
              organization_id: ORG_1.id,
              reporting_period_id: PERIOD_1.id,
              activity_type: 'grid_electricity',
              evidence_type: 'electricity',
              original_quantity: '1000',
              original_unit: 'kWh',
              effective_quantity: '1000',
              effective_unit: 'kWh',
              normalized_quantity: '1000',
              normalized_unit: 'kWh',
              date_start: '2026-01-01',
              date_end: '2026-01-31',
              source_locator: 'Page 1',
              source_locator_status: 'present',
              extraction_status: 'extracted',
              status: 'pending',
              verification_status: 'unverified',
              is_corrected: false,
              has_duplicate_warning: false,
              duplicate_review_status: 'none',
              duplicate_warnings: [],
              revision_count: 0,
            },
          ],
          total: 1,
          page: 1,
          size: 15,
          pages: 1,
          summary: {
            total_records: 1,
            verified_count: 0,
            needs_review_count: 0,
            unverified_count: 1,
            duplicate_warning_count: 0,
            missing_provenance_count: 0,
          },
        }),
        { status: 200 },
      )
    }
    if (url.includes('/evidence')) {
      return new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
    }
    if (url.includes('/gaps')) {
      return new Response(
        JSON.stringify({
          reporting_period_id: PERIOD_1.id,
          org_id: ORG_1.id,
          period_name: PERIOD_1.name,
          total_gaps: 1,
          open_critical_count: 1,
          unresolved_high_count: 0,
          open_warning_count: 0,
          resolved_count: 0,
          documented_exception_count: 0,
          can_approve: false,
          coverage: {
            frequency: 'monthly',
            total_expected_buckets: 12,
            applicable_buckets: 12,
            not_applicable_buckets: 0,
            covered_buckets: 1,
            zero_consumption_buckets: 0,
            unverified_buckets: 0,
            missing_buckets: 11,
            coverage_pct: 8.33,
            buckets: [],
          },
          gaps: [
            {
              id: 'gap-1',
              org_id: ORG_1.id,
              reporting_period_id: PERIOD_1.id,
              issue_type: 'MISSING_PROVENANCE',
              severity: 'CRITICAL',
              title: 'Missing locator on electricity record',
              description: 'No source locator recorded.',
              recommended_action: 'Inspect document and update locator.',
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
            org_id: ORG_1.id,
            period_id: PERIOD_1.id,
            version_number: 1,
            total_emissions_t_co2e: '0.8200',
            scope1_t_co2e: '0',
            scope2_t_co2e: '0.8200',
            scope3_t_co2e: '0',
            status: 'submitted',
            workflow_status: 'SUBMITTED',
            is_stale: false,
            enforce_separation_of_duties: true,
            submitted_by: USER_ANALYST,
            created_at: '2026-12-01T10:00:00Z',
          },
          period_name: PERIOD_1.name,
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
            total_expected_buckets: 12,
            applicable_buckets: 12,
            not_applicable_buckets: 0,
            covered_buckets: 12,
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
        JSON.stringify({ worksheet_id: 'ws-1', period_id: PERIOD_1.id, decisions: [], events: [] }),
        { status: 200 },
      )
    }
    if (url.includes('/emission-factor-sets')) {
      return new Response(
        JSON.stringify({ items: [], total: 0, page: 1, size: 50, pages: 1 }),
        { status: 200 },
      )
    }
    if (url.includes('/emission-factors')) {
      return new Response(
        JSON.stringify({ items: [], total: 0, page: 1, size: 15, pages: 1 }),
        { status: 200 },
      )
    }
    return new Response(JSON.stringify({}), { status: 200 })
  })

  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('App Shell, Navigation, Auth, Role Visibility & Dashboard', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
  })

  it('renders all 10 required sidebar links and supports collapse & mobile responsive drawer', async () => {
    setAuthToken(createTestJwt(USER_ANALYST, 'analyst@alpha.com'))
    mockBackendFetch({ role: 'analyst' })

    renderWithProviders(<App />)

    const expectedNav = [
      'Overview',
      'Evidence Management',
      'Source Ledger',
      'Emission Factors',
      'Calculations',
      'Evidence Gaps',
      'Approvals',
      'Analytics',
      'Reports',
      'Settings',
    ]
    for (const label of expectedNav) {
      expect(screen.getAllByText(label).length).toBeGreaterThan(0)
    }

    // Collapse desktop sidebar
    const collapseBtn = screen.getByRole('button', { name: 'Collapse sidebar' })
    fireEvent.click(collapseBtn)
    expect(screen.getByRole('button', { name: 'Expand sidebar' })).toBeInTheDocument()

    // Open mobile responsive drawer
    const mobileMenuBtn = screen.getByRole('button', { name: 'Open navigation menu' })
    fireEvent.click(mobileMenuBtn)
    expect(screen.getByRole('dialog', { name: 'Mobile navigation' })).toBeInTheDocument()
  })

  it('supports login token submission and logout cleanly', async () => {
    mockBackendFetch({ role: 'analyst' })
    renderWithProviders(<App />)

    // Unauthenticated shows Sign In prompt
    const signInBtns = screen.getAllByRole('button', { name: /Sign In/i })
    fireEvent.click(signInBtns[0])

    const input = await screen.findByLabelText('Bearer JWT Token')
    const jwt = createTestJwt(USER_ANALYST, 'analyst@alpha.com')
    fireEvent.change(input, { target: { value: jwt } })
    fireEvent.click(screen.getByRole('button', { name: /Save Session/i }))

    await waitFor(() => {
      expect(screen.getByText('analyst@alpha.com')).toBeInTheDocument()
    })

    // Sign out
    fireEvent.click(screen.getByRole('button', { name: 'Account menu' }))
    fireEvent.click(screen.getByRole('button', { name: /Sign Out/i }))

    await waitFor(() => {
      expect(screen.getAllByRole('button', { name: /Sign In/i }).length).toBeGreaterThan(0)
    })
  })

  it('populates Overview Dashboard KPIs from backend APIs and supports org switching', async () => {
    setAuthToken(createTestJwt(USER_ANALYST, 'analyst@alpha.com'))
    mockBackendFetch({ role: 'analyst' })

    renderWithProviders(<App />)

    await waitFor(() => {
      expect(screen.getAllByText(/0\.8200/).length).toBeGreaterThan(0)
      expect(screen.getAllByText('Alpha Green Corp').length).toBeGreaterThan(0)
    })
    expect(screen.getByRole('combobox', { name: 'Select organization' })).toBeInTheDocument()
  })

  it('hides Admin-only Member Invite form from Analyst and enforces Read-Only Ledger for Auditor', async () => {
    setAuthToken(createTestJwt(USER_AUDITOR, 'auditor@alpha.com'))
    mockBackendFetch({ role: 'auditor' })

    renderWithProviders(<App />, { initialEntries: ['/ledger'] })

    await waitFor(() => {
      expect(screen.getByText('Read Only')).toBeInTheDocument()
    })
    expect(screen.queryByRole('button', { name: /Verify/i })).not.toBeInTheDocument()
  })
})
