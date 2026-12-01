import { Routes, Route } from 'react-router-dom'
import { Layout } from '@/components/layout/Layout'
import { CalculationWorksheet } from '@/pages/CalculationWorksheet'
import { Dashboard } from '@/pages/Dashboard'
import { EmissionFactors } from '@/pages/EmissionFactors'
import { NotFound } from '@/pages/NotFound'
import { SourceLedger } from '@/pages/SourceLedger'

function App() {
  return (
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<Dashboard />} />
        {/* Phase 2+ pages will be registered here */}
        <Route path="evidence" element={<NotFound />} />
        <Route path="ledger" element={<SourceLedger />} />
        <Route path="factors" element={<EmissionFactors />} />
        <Route path="calculations" element={<CalculationWorksheet />} />
        <Route path="analytics" element={<NotFound />} />
        <Route path="reports" element={<NotFound />} />
        <Route path="audit" element={<NotFound />} />
        <Route path="settings" element={<NotFound />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}

export default App
