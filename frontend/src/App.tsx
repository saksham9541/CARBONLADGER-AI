import { Routes, Route } from 'react-router-dom'
import { Layout } from '@/components/layout/Layout'
import { Analytics } from '@/pages/Analytics'
import { ApprovalReview } from '@/pages/ApprovalReview'
import { CalculationWorksheet } from '@/pages/CalculationWorksheet'
import { Dashboard } from '@/pages/Dashboard'
import { EmissionFactors } from '@/pages/EmissionFactors'
import { EvidenceManagement } from '@/pages/EvidenceManagement'
import { EvidenceReview } from '@/pages/EvidenceReview'
import { NotFound } from '@/pages/NotFound'
import { Reports } from '@/pages/Reports'
import { Settings } from '@/pages/Settings'
import { SourceLedger } from '@/pages/SourceLedger'

function App() {
  return (
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<Dashboard />} />
        <Route path="evidence" element={<EvidenceManagement />} />
        <Route path="ledger" element={<SourceLedger />} />
        <Route path="factors" element={<EmissionFactors />} />
        <Route path="calculations" element={<CalculationWorksheet />} />
        <Route path="exceptions" element={<EvidenceReview />} />
        <Route path="audit" element={<ApprovalReview />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="reports" element={<Reports />} />
        <Route path="settings" element={<Settings />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

export default App
