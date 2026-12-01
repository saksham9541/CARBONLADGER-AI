import { useState } from 'react'
import {
  AlertTriangle,
  Bell,
  Building2,
  Calendar,
  KeyRound,
  Leaf,
  LogOut,
  Menu,
  Monitor,
  Moon,
  Search,
  Sun,
  UserCircle2,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTheme } from '@/contexts/ThemeContext'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { useToast } from '@/contexts/ToastContext'
import { usePeriodGaps, useWorksheetApprovalStatus } from '@/hooks/useCarbonQueries'
import { APP_NAME, APP_VERSION } from '@/lib/constants'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'

export function Navbar() {
  const { theme, setTheme } = useTheme()
  const toast = useToast()
  const {
    isAuthenticated,
    identity,
    activeRole,
    openAuthModal,
    logout,
    organizations,
    selectedOrgId,
    setSelectedOrgId,
    periods,
    selectedPeriodId,
    setSelectedPeriodId,
    globalSearch,
    setGlobalSearch,
    mobileSidebarOpen,
    setMobileSidebarOpen,
  } = useWorkspace()

  const [notifOpen, setNotifOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)

  const gapsQuery = usePeriodGaps(selectedPeriodId)
  const approvalQuery = useWorksheetApprovalStatus(selectedPeriodId)

  const openBlockingCount =
    (gapsQuery.data?.open_critical_count ?? 0) + (gapsQuery.data?.unresolved_high_count ?? 0)
  const wsStatus = approvalQuery.data?.worksheet.workflow_status
  const isStale = approvalQuery.data?.worksheet.is_stale ?? false
  const hasPendingApproval = wsStatus === 'SUBMITTED' || wsStatus === 'UNDER_REVIEW' || isStale
  const notificationCount = (openBlockingCount > 0 ? 1 : 0) + (hasPendingApproval ? 1 : 0)

  const cycleTheme = () => {
    const next = theme === 'light' ? 'dark' : theme === 'dark' ? 'system' : 'light'
    setTheme(next)
  }

  return (
    <header className="sticky top-0 z-40 w-full border-b bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/80">
      <div className="flex h-14 items-center gap-3 px-4 lg:px-6">
        {/* Mobile menu button */}
        <button
          type="button"
          onClick={() => setMobileSidebarOpen(!mobileSidebarOpen)}
          aria-label="Open navigation menu"
          className="inline-flex lg:hidden items-center justify-center rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
        >
          <Menu className="h-5 w-5" />
        </button>

        {/* Brand */}
        <Link to="/" className="flex items-center gap-2 font-semibold select-none shrink-0">
          <div className="flex items-center justify-center h-8 w-8 rounded-lg bg-primary text-primary-foreground shadow-sm">
            <Leaf className="h-4 w-4" />
          </div>
          <div className="leading-none">
            <span className="text-sm font-bold tracking-tight text-foreground">CARBONLEDGER AI</span>
            <span className="hidden xl:block text-[10px] text-muted-foreground font-normal">
              {APP_NAME} · v{APP_VERSION}
            </span>
          </div>
        </Link>

        {/* Organization & Reporting Period Selectors */}
        {isAuthenticated && (
          <div className="hidden md:flex items-center gap-2 ml-2">
            {organizations.length > 0 && (
              <div className="flex items-center gap-1.5 rounded-md border bg-background px-2 py-1">
                <Building2 className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                <select
                  aria-label="Select organization"
                  value={selectedOrgId}
                  onChange={(e) => setSelectedOrgId(e.target.value)}
                  className="bg-transparent text-xs font-medium focus:outline-none max-w-[160px]"
                >
                  {organizations.map((org) => (
                    <option key={org.id} value={org.id} className="bg-background text-foreground">
                      {org.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {periods.length > 0 && (
              <div className="flex items-center gap-1.5 rounded-md border bg-background px-2 py-1">
                <Calendar className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                <select
                  aria-label="Select reporting period"
                  value={selectedPeriodId}
                  onChange={(e) => setSelectedPeriodId(e.target.value)}
                  className="bg-transparent text-xs font-medium focus:outline-none max-w-[165px]"
                >
                  {periods.map((p) => (
                    <option key={p.id} value={p.id} className="bg-background text-foreground">
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        )}

        {/* Global Search */}
        <div className="relative hidden sm:flex flex-1 max-w-xs ml-auto">
          <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
          <input
            type="search"
            aria-label="Global workspace search"
            value={globalSearch}
            onChange={(e) => setGlobalSearch(e.target.value)}
            placeholder="Filter ledger, gaps, factors…"
            className="w-full rounded-md border bg-background pl-8 pr-3 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-ring"
          />
        </div>

        <div className="flex items-center gap-1.5 ml-auto sm:ml-0">
          {/* Theme selector */}
          <button
            type="button"
            onClick={cycleTheme}
            aria-label={`Theme: ${theme}. Click to switch`}
            title={`Theme: ${theme}`}
            className="inline-flex items-center gap-1.5 rounded-md border bg-background px-2.5 py-1.5 text-xs font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
          >
            {theme === 'dark' ? (
              <Moon className="h-3.5 w-3.5" />
            ) : theme === 'system' ? (
              <Monitor className="h-3.5 w-3.5" />
            ) : (
              <Sun className="h-3.5 w-3.5" />
            )}
            <span className="hidden xl:inline capitalize">{theme}</span>
          </button>

          {/* Notifications */}
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                setNotifOpen((v) => !v)
                setProfileOpen(false)
              }}
              aria-label="Notifications"
              className="relative inline-flex h-8 w-8 items-center justify-center rounded-md border bg-background text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              <Bell className="h-4 w-4" />
              {notificationCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full bg-destructive text-[10px] font-bold text-destructive-foreground">
                  {notificationCount}
                </span>
              )}
            </button>

            {notifOpen && (
              <div className="absolute right-0 mt-2 w-80 rounded-xl border bg-popover p-3 shadow-xl text-xs space-y-2 z-50">
                <div className="font-semibold text-sm">Assurance Alerts</div>
                {!isAuthenticated || !selectedPeriodId ? (
                  <p className="text-muted-foreground">Select an organization and reporting period to view alerts.</p>
                ) : notificationCount === 0 ? (
                  <p className="text-muted-foreground">No blocking evidence gaps or pending stale flags.</p>
                ) : (
                  <div className="space-y-2">
                    {openBlockingCount > 0 && (
                      <Link
                        to="/exceptions"
                        onClick={() => setNotifOpen(false)}
                        className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200"
                      >
                        <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                        <div>
                          <div className="font-semibold">{openBlockingCount} Blocking Gap(s)</div>
                          <div className="opacity-80">Review critical & high severity evidence gaps.</div>
                        </div>
                      </Link>
                    )}
                    {hasPendingApproval && (
                      <Link
                        to="/audit"
                        onClick={() => setNotifOpen(false)}
                        className="block rounded-lg border p-2.5 hover:bg-muted/50"
                      >
                        <div className="font-semibold">
                          Worksheet {wsStatus?.replace(/_/g, ' ')} {isStale ? '(STALE)' : ''}
                        </div>
                        <div className="text-muted-foreground">Open Approvals Center to review status.</div>
                      </Link>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Profile / Auth */}
          {isAuthenticated ? (
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setProfileOpen((v) => !v)
                  setNotifOpen(false)
                }}
                aria-label="Account menu"
                className="inline-flex items-center gap-2 rounded-md border bg-background px-2.5 py-1.5 text-xs font-medium hover:bg-accent"
              >
                <UserCircle2 className="h-4 w-4 text-primary" />
                <span className="hidden md:inline max-w-[130px] truncate">
                  {identity?.email || 'Authenticated'}
                </span>
                {activeRole && (
                  <Badge variant="secondary" className="hidden sm:inline-flex text-[10px] uppercase">
                    {activeRole}
                  </Badge>
                )}
              </button>

              {profileOpen && (
                <div className="absolute right-0 mt-2 w-64 rounded-xl border bg-popover p-3 shadow-xl text-xs space-y-2.5 z-50">
                  <div>
                    <div className="font-semibold truncate">{identity?.email || 'API User'}</div>
                    <div className="text-muted-foreground capitalize">
                      Role: {activeRole || 'Member'}
                    </div>
                  </div>
                  <div className="flex flex-col gap-1 border-t pt-2">
                    <button
                      type="button"
                      onClick={() => {
                        setProfileOpen(false)
                        openAuthModal()
                      }}
                      className="flex items-center gap-2 rounded-md px-2 py-1.5 text-left hover:bg-muted"
                    >
                      <KeyRound className="h-3.5 w-3.5" /> Update Session Token
                    </button>
                    <Link
                      to="/settings"
                      onClick={() => setProfileOpen(false)}
                      className="flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-muted"
                    >
                      Settings & Preferences
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setProfileOpen(false)
                        logout()
                        toast.info('Signed out', 'Session cleared.')
                      }}
                      className="flex items-center gap-2 rounded-md px-2 py-1.5 text-left text-destructive hover:bg-destructive/10"
                    >
                      <LogOut className="h-3.5 w-3.5" /> Sign Out
                    </button>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <Button size="sm" onClick={openAuthModal}>
              <KeyRound className="mr-1.5 h-3.5 w-3.5" /> Sign In
            </Button>
          )}
        </div>
      </div>
    </header>
  )
}
