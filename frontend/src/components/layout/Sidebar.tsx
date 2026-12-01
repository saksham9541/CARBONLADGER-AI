import {
  AlertTriangle,
  BarChart3,
  BookOpen,
  Calculator,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileText,
  FlaskConical,
  LayoutDashboard,
  Settings,
  Upload,
  X,
} from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { cn } from '@/lib/utils'

interface NavItem {
  label: string
  icon: typeof LayoutDashboard
  to: string
  badge?: string
  disabled?: boolean
}

export function Sidebar() {
  const {
    sidebarCollapsed,
    setSidebarCollapsed,
    mobileSidebarOpen,
    setMobileSidebarOpen,
    activeRole,
    isAuthenticated,
  } = useWorkspace()

  const navGroups: Array<{ label: string; items: NavItem[] }> = [
    {
      label: 'Core',
      items: [{ label: 'Overview', icon: LayoutDashboard, to: '/' }],
    },
    {
      label: 'Data & Ledger',
      items: [
        { label: 'Evidence Management', icon: Upload, to: '/evidence' },
        { label: 'Source Ledger', icon: BookOpen, to: '/ledger' },
        { label: 'Emission Factors', icon: FlaskConical, to: '/factors' },
        { label: 'Calculations', icon: Calculator, to: '/calculations' },
      ],
    },
    {
      label: 'Assurance',
      items: [
        { label: 'Evidence Gaps', icon: AlertTriangle, to: '/exceptions' },
        {
          label: 'Approvals',
          icon: ClipboardCheck,
          to: '/audit',
          badge: activeRole === 'auditor' ? 'Audit' : undefined,
        },
      ],
    },
    {
      label: 'Insights & Admin',
      items: [
        { label: 'Analytics', icon: BarChart3, to: '/analytics' },
        { label: 'Reports', icon: FileText, to: '/reports' },
        { label: 'Settings', icon: Settings, to: '/settings' },
      ],
    },
  ]

  const renderLinks = (isMobile: boolean) => (
    <div className="flex flex-1 flex-col justify-between overflow-y-auto py-4">
      <div>
        {navGroups.map((group) => (
          <div key={group.label} className="mb-4">
            {(!sidebarCollapsed || isMobile) && (
              <p className="px-4 py-1 text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
                {group.label}
              </p>
            )}
            <nav aria-label={group.label} className="flex flex-col gap-0.5 px-2">
              {group.items.map(({ label, icon: Icon, to, badge }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  onClick={() => {
                    if (isMobile) setMobileSidebarOpen(false)
                  }}
                  title={sidebarCollapsed && !isMobile ? label : undefined}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                      sidebarCollapsed && !isMobile && 'justify-center px-2',
                      isActive
                        ? 'bg-primary text-primary-foreground shadow-sm'
                        : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground',
                    )
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  {(!sidebarCollapsed || isMobile) && (
                    <span className="flex-1 truncate">{label}</span>
                  )}
                  {(!sidebarCollapsed || isMobile) && badge && (
                    <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200">
                      {badge}
                    </span>
                  )}
                </NavLink>
              ))}
            </nav>
          </div>
        ))}
      </div>

      {/* Role & collapse footer */}
      <div className="border-t px-3 pt-3 space-y-2">
        {(!sidebarCollapsed || isMobile) && (
          <div className="rounded-lg bg-muted/60 px-3 py-2 text-xs">
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
              Access Scope
            </div>
            <div className="mt-0.5 font-semibold capitalize text-foreground">
              {isAuthenticated ? activeRole || 'Member' : 'Not Signed In'}
            </div>
          </div>
        )}
        {!isMobile && (
          <button
            type="button"
            onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="flex w-full items-center justify-center gap-2 rounded-lg border bg-card px-2 py-1.5 text-xs font-medium text-muted-foreground hover:bg-accent hover:text-accent-foreground transition-colors"
          >
            {sidebarCollapsed ? (
              <ChevronRight className="h-4 w-4" />
            ) : (
              <>
                <ChevronLeft className="h-4 w-4" />
                <span>Collapse Sidebar</span>
              </>
            )}
          </button>
        )}
      </div>
    </div>
  )

  return (
    <>
      {/* Desktop persistent collapsible sidebar */}
      <aside
        className={cn(
          'hidden lg:flex flex-col border-r bg-card/60 shrink-0 transition-all duration-200',
          sidebarCollapsed ? 'w-16' : 'w-60',
        )}
      >
        {renderLinks(false)}
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-50 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Mobile navigation"
        >
          <div
            className="fixed inset-0 bg-black/50"
            onClick={() => setMobileSidebarOpen(false)}
          />
          <aside className="relative z-10 flex w-72 max-w-[80vw] flex-col border-r bg-background shadow-xl">
            <div className="flex h-14 items-center justify-between border-b px-4">
              <span className="font-bold text-primary">CARBONLEDGER AI</span>
              <button
                type="button"
                onClick={() => setMobileSidebarOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-md p-1.5 hover:bg-muted"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {renderLinks(true)}
          </aside>
        </div>
      )}
    </>
  )
}
