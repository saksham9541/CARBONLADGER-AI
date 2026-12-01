import { Download, FileCheck2, FileText, Info, Lock } from 'lucide-react'
import { useWorkspace } from '@/contexts/WorkspaceContext'
import { usePeriodWorksheets } from '@/hooks/useCarbonQueries'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { ResponsiveTable } from '@/components/ui/data-table'
import { AuthRequiredBanner, EmptyState } from '@/components/ui/empty-state'
import { TableSkeleton } from '@/components/ui/skeleton'
import type { WorksheetVersionSummary } from '@/types/api'

export function Reports() {
  const {
    isAuthenticated,
    openAuthModal,
    selectedOrganization,
    selectedPeriodId,
    selectedPeriod,
    preferences,
  } = useWorkspace()

  const worksheetsQuery = usePeriodWorksheets(selectedPeriodId)

  const downloadFrozenSnapshotJson = (ws: WorksheetVersionSummary) => {
    if (!ws.snapshot_data) return
    const blob = new Blob([JSON.stringify(ws.snapshot_data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `worksheet_v${ws.version_number}_${selectedPeriod?.name || ws.period_id}_snapshot.json`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Reports & Finalized Snapshots</h1>
        <p className="text-sm text-muted-foreground">
          Inspect approved and finalized inventory worksheet versions per organization and reporting period.
        </p>
      </div>

      {/* Explicit transparency regarding pending backend Report Export APIs */}
      <Card className="border-amber-200 bg-amber-50/70 dark:border-amber-800 dark:bg-amber-950/30">
        <CardContent className="py-3.5 flex items-start gap-3 text-xs text-amber-900 dark:text-amber-200">
          <Info className="h-4 w-4 shrink-0 mt-0.5" />
          <div>
            <strong>Backend Export API Integration Status:</strong> Dedicated PDF / XLSX statutory report generation endpoints (<code className="font-mono">POST /api/reports</code>, <code className="font-mono">GET /api/reports/&#123;id&#125;/export</code>) are scheduled for Phase 9 and are not yet active on the backend. This page shows live backend <code className="font-mono">WorksheetVersion</code> records and allows downloading frozen JSON audit snapshots where already captured.
          </div>
        </CardContent>
      </Card>

      {!isAuthenticated && <AuthRequiredBanner onOpenAuth={openAuthModal} />}

      {isAuthenticated && (
        <Card className="cl-card-shadow">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <FileText className="h-4 w-4 text-primary" /> Period Reporting Statements
            </CardTitle>
            <CardDescription>
              {selectedOrganization?.name || 'Organization'} · {selectedPeriod?.name || 'Select a reporting period'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {worksheetsQuery.isLoading ? (
              <TableSkeleton rows={4} />
            ) : (worksheetsQuery.data ?? []).length === 0 ? (
              <EmptyState
                icon={<FileCheck2 className="h-9 w-9" />}
                title="No worksheet statements yet"
                description="Submit a calculation worksheet in the Approvals Center to generate a verifiable reporting statement snapshot."
              />
            ) : (
              <ResponsiveTable>
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b bg-muted/30 text-xs uppercase text-muted-foreground">
                      <th className="py-2.5 px-3">Organization & Period</th>
                      <th className="py-2.5 px-3">Version</th>
                      <th className="py-2.5 px-3">Report Status</th>
                      <th className="py-2.5 px-3">Approval Status</th>
                      <th className="py-2.5 px-3">Total Emissions</th>
                      <th className="py-2.5 px-3">Created</th>
                      <th className="py-2.5 px-3">Finalized</th>
                      <th className="py-2.5 px-3 text-right">Available Export</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {worksheetsQuery.data!.map((ws) => (
                      <tr key={ws.id} className="hover:bg-muted/20">
                        <td className="py-3 px-3">
                          <div className="font-medium">{selectedOrganization?.name || 'Organization'}</div>
                          <div className="text-xs text-muted-foreground">{selectedPeriod?.name || ws.period_id}</div>
                        </td>
                        <td className="py-3 px-3 font-mono text-xs">v{ws.version_number}</td>
                        <td className="py-3 px-3">
                          <Badge variant="outline">{ws.status}</Badge>
                        </td>
                        <td className="py-3 px-3">
                          <Badge
                            variant={
                              ws.workflow_status === 'FINALIZED' || ws.workflow_status === 'APPROVED'
                                ? 'success'
                                : ws.workflow_status === 'REJECTED'
                                  ? 'destructive'
                                  : 'warning'
                            }
                            className="gap-1"
                          >
                            {ws.workflow_status === 'FINALIZED' && <Lock className="h-3 w-3" />}
                            {ws.workflow_status}
                          </Badge>
                        </td>
                        <td className="py-3 px-3 font-semibold">
                          {Number(ws.total_emissions_t_co2e).toFixed(preferences.decimalPrecision)} tCO2e
                        </td>
                        <td className="py-3 px-3 text-xs text-muted-foreground">
                          {new Date(ws.created_at).toLocaleDateString()}
                        </td>
                        <td className="py-3 px-3 text-xs text-muted-foreground">
                          {ws.finalized_at ? new Date(ws.finalized_at).toLocaleDateString() : '—'}
                        </td>
                        <td className="py-3 px-3 text-right">
                          {ws.snapshot_data ? (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => downloadFrozenSnapshotJson(ws)}
                            >
                              <Download className="mr-1.5 h-3.5 w-3.5" /> Snapshot JSON
                            </Button>
                          ) : (
                            <span className="text-xs text-muted-foreground">Pending submission</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ResponsiveTable>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
