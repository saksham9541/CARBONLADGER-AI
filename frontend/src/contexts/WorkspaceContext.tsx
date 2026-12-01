import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  api,
  apiOrThrow,
  decodeJwtIdentity,
  getAuthToken,
  onUnauthorizedSession,
  setAuthToken,
  type JwtIdentity,
} from '@/lib/api'
import type {
  OrganizationDetail,
  OrganizationMember,
  OrganizationRole,
  ReportingPeriodItem,
} from '@/types/api'

export interface UserDisplayPreferences {
  emissionsUnit: 'tCO2e' | 'kgCO2e'
  decimalPrecision: 2 | 4 | 6
  notifyGapScan: boolean
  notifyApprovalEvents: boolean
  notifyStaleWarnings: boolean
}

const DEFAULT_PREFS: UserDisplayPreferences = {
  emissionsUnit: 'tCO2e',
  decimalPrecision: 4,
  notifyGapScan: true,
  notifyApprovalEvents: true,
  notifyStaleWarnings: true,
}

const ORG_KEY = 'carbonledger_selected_org'
const PERIOD_KEY = 'carbonledger_selected_period'
const PREFS_KEY = 'carbonledger_prefs'

interface WorkspaceContextValue {
  token: string | null
  identity: JwtIdentity | null
  isAuthenticated: boolean
  authModalOpen: boolean
  sessionExpiredMessage: string | null
  openAuthModal: () => void
  closeAuthModal: () => void
  loginWithToken: (token: string) => void
  logout: () => void

  organizations: OrganizationDetail[]
  selectedOrgId: string
  setSelectedOrgId: (orgId: string) => void
  selectedOrganization: OrganizationDetail | null
  orgsLoading: boolean

  periods: ReportingPeriodItem[]
  selectedPeriodId: string
  setSelectedPeriodId: (periodId: string) => void
  selectedPeriod: ReportingPeriodItem | null
  periodsLoading: boolean

  members: OrganizationMember[]
  currentMembership: OrganizationMember | null
  activeRole: OrganizationRole | null
  canWrite: boolean
  canAudit: boolean
  isAdmin: boolean

  globalSearch: string
  setGlobalSearch: (q: string) => void
  sidebarCollapsed: boolean
  setSidebarCollapsed: (v: boolean) => void
  mobileSidebarOpen: boolean
  setMobileSidebarOpen: (v: boolean) => void

  preferences: UserDisplayPreferences
  updatePreferences: (patch: Partial<UserDisplayPreferences>) => void
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null)

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient()
  const [token, setTokenState] = useState<string | null>(() => getAuthToken())
  const [authModalOpen, setAuthModalOpen] = useState<boolean>(false)
  const [sessionExpiredMessage, setSessionExpiredMessage] = useState<string | null>(null)

  const [selectedOrgId, setSelectedOrgIdState] = useState<string>(() => {
    try {
      return localStorage.getItem(ORG_KEY) || ''
    } catch {
      return ''
    }
  })

  const [selectedPeriodId, setSelectedPeriodIdState] = useState<string>(() => {
    try {
      return localStorage.getItem(PERIOD_KEY) || ''
    } catch {
      return ''
    }
  })

  const [globalSearch, setGlobalSearch] = useState<string>('')
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState<boolean>(false)

  const [preferences, setPreferences] = useState<UserDisplayPreferences>(() => {
    try {
      const raw = localStorage.getItem(PREFS_KEY)
      return raw ? { ...DEFAULT_PREFS, ...(JSON.parse(raw) as Partial<UserDisplayPreferences>) } : DEFAULT_PREFS
    } catch {
      return DEFAULT_PREFS
    }
  })

  const identity = useMemo(() => decodeJwtIdentity(token), [token])

  useEffect(() => {
    return onUnauthorizedSession((msg) => {
      setSessionExpiredMessage(msg)
      setAuthModalOpen(true)
    })
  }, [])

  const loginWithToken = useCallback(
    (newToken: string) => {
      const cleaned = newToken.trim()
      setAuthToken(cleaned || null)
      setTokenState(cleaned || null)
      setSessionExpiredMessage(null)
      setAuthModalOpen(false)
      qc.invalidateQueries()
    },
    [qc],
  )

  const logout = useCallback(() => {
    setAuthToken(null)
    setTokenState(null)
    setSelectedOrgIdState('')
    setSelectedPeriodIdState('')
    try {
      localStorage.removeItem(ORG_KEY)
      localStorage.removeItem(PERIOD_KEY)
    } catch {
      // Ignore
    }
    setSessionExpiredMessage(null)
    qc.clear()
  }, [qc])

  const setSelectedOrgId = useCallback((orgId: string) => {
    setSelectedOrgIdState(orgId)
    setSelectedPeriodIdState('')
    try {
      if (orgId) localStorage.setItem(ORG_KEY, orgId)
      else localStorage.removeItem(ORG_KEY)
      localStorage.removeItem(PERIOD_KEY)
    } catch {
      // Ignore
    }
  }, [])

  const setSelectedPeriodId = useCallback((periodId: string) => {
    setSelectedPeriodIdState(periodId)
    try {
      if (periodId) localStorage.setItem(PERIOD_KEY, periodId)
      else localStorage.removeItem(PERIOD_KEY)
    } catch {
      // Ignore
    }
  }, [])

  const updatePreferences = useCallback((patch: Partial<UserDisplayPreferences>) => {
    setPreferences((prev) => {
      const next = { ...prev, ...patch }
      try {
        localStorage.setItem(PREFS_KEY, JSON.stringify(next))
      } catch {
        // Ignore
      }
      return next
    })
  }, [])

  const orgsQuery = useQuery({
    queryKey: ['organizations', Boolean(token)],
    queryFn: () => apiOrThrow(api.get<OrganizationDetail[]>('/api/organizations')),
    enabled: Boolean(token),
  })

  const organizations = useMemo(() => orgsQuery.data ?? [], [orgsQuery.data])

  useEffect(() => {
    if (organizations.length > 0 && !organizations.some((o) => o.id === selectedOrgId)) {
      setSelectedOrgId(organizations[0].id)
    }
  }, [organizations, selectedOrgId, setSelectedOrgId])

  const periodsQuery = useQuery({
    queryKey: ['reporting-periods', selectedOrgId],
    queryFn: () =>
      apiOrThrow(api.get<ReportingPeriodItem[]>(`/api/organizations/${selectedOrgId}/reporting-periods`)),
    enabled: Boolean(token && selectedOrgId),
  })

  const periods = useMemo(() => periodsQuery.data ?? [], [periodsQuery.data])

  useEffect(() => {
    if (periods.length > 0 && !periods.some((p) => p.id === selectedPeriodId)) {
      setSelectedPeriodId(periods[0].id)
    }
  }, [periods, selectedPeriodId, setSelectedPeriodId])

  const membersQuery = useQuery({
    queryKey: ['organization-members', selectedOrgId],
    queryFn: () =>
      apiOrThrow(api.get<OrganizationMember[]>(`/api/organizations/${selectedOrgId}/members`)),
    enabled: Boolean(token && selectedOrgId),
  })

  const members = useMemo(() => membersQuery.data ?? [], [membersQuery.data])

  // Match authoritative role strictly from backend OrganizationMembership response
  const currentMembership = useMemo(() => {
    if (!identity || members.length === 0) return null
    return (
      members.find((m) => identity.sub && m.user_id === identity.sub) ||
      members.find((m) => identity.email && m.email?.toLowerCase() === identity.email.toLowerCase()) ||
      null
    )
  }, [identity, members])

  const activeRole = (currentMembership?.role as OrganizationRole | undefined) ?? null
  const isAdmin = activeRole === 'admin'
  const canWrite = activeRole === 'admin' || activeRole === 'analyst' || activeRole === null
  const canAudit = activeRole === 'admin' || activeRole === 'auditor'

  const selectedOrganization = useMemo(
    () => organizations.find((o) => o.id === selectedOrgId) || null,
    [organizations, selectedOrgId],
  )
  const selectedPeriod = useMemo(
    () => periods.find((p) => p.id === selectedPeriodId) || null,
    [periods, selectedPeriodId],
  )

  return (
    <WorkspaceContext.Provider
      value={{
        token,
        identity,
        isAuthenticated: Boolean(token && !identity?.isExpired),
        authModalOpen,
        sessionExpiredMessage,
        openAuthModal: () => setAuthModalOpen(true),
        closeAuthModal: () => setAuthModalOpen(false),
        loginWithToken,
        logout,

        organizations,
        selectedOrgId,
        setSelectedOrgId,
        selectedOrganization,
        orgsLoading: orgsQuery.isLoading,

        periods,
        selectedPeriodId,
        setSelectedPeriodId,
        selectedPeriod,
        periodsLoading: periodsQuery.isLoading,

        members,
        currentMembership,
        activeRole,
        canWrite,
        canAudit,
        isAdmin,

        globalSearch,
        setGlobalSearch,
        sidebarCollapsed,
        setSidebarCollapsed,
        mobileSidebarOpen,
        setMobileSidebarOpen,

        preferences,
        updatePreferences,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export function useWorkspace() {
  const ctx = useContext(WorkspaceContext)
  if (!ctx) throw new Error('useWorkspace must be used inside WorkspaceProvider')
  return ctx
}
