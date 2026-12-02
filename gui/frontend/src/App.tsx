import { useState, type JSX } from 'react'
import { Layout } from './components/Layout'
import { type PageId } from './components/Nav'
import { Dashboard } from './pages/Dashboard'
import { LiveRPG } from './pages/LiveRPG'
import { SignalLaboratory } from './pages/SignalLaboratory'
import { AnemiaResearch } from './pages/AnemiaResearch'
import { ResearchReports } from './pages/ResearchReports'
import { Settings } from './pages/Settings'
import './App.css'

const PAGE: Record<PageId, () => JSX.Element> = {
  dashboard: Dashboard,
  live: LiveRPG,
  laboratory: SignalLaboratory,
  anemia: AnemiaResearch,
  reports: ResearchReports,
  settings: Settings,
}

export default function App() {
  const [activePage, setActivePage] = useState<PageId>('dashboard')
  const Page = PAGE[activePage]

  return (
    <Layout activePage={activePage} onSelect={setActivePage}>
      <Page />
    </Layout>
  )
}
