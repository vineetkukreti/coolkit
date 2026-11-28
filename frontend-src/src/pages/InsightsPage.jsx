import { Navigate } from 'react-router-dom'
import { BarChart3, Target, Brain, LineChart, Search, LayoutDashboard } from 'lucide-react'
import PageTabs, { useTabState } from '../components/PageTabs'
import PageHeader from '../components/ui/PageHeader'
import { EmptyState } from '../components/ui/States'
import { useJourney } from '../lib/journey'
import EmailAnalytics from './EmailAnalytics'
import QualityDashboard from './QualityDashboard'
import SkillsIntelligence from './SkillsIntelligence'
import Overview from '../components/insights/Overview'

const TABS = [
  { key: 'overview', label: 'Overview', icon: LayoutDashboard },
  { key: 'analytics', label: 'Email results', icon: BarChart3 },
  { key: 'quality', label: 'Job fit', icon: Target },
  { key: 'skills', label: 'Skills in demand', icon: Brain },
  // Market Intel keeps its own route (/market) and ?tab= state; this tab hands off to it.
  { key: 'market', label: 'Market', icon: LineChart },
]

export default function InsightsPage() {
  const [tab, setTab] = useTabState('overview')
  const journey = useJourney()
  // Nothing to analyse until the user has applied or sent outreach.
  const tooEarly = !journey.loading && !journey.steps.some((s) => (s.key === 'apply' || s.key === 'outreach') && s.done)

  return (
    <div className="flex flex-col h-full">
      <PageHeader
        title="Insights"
        purpose="See what's working: which emails get replies and which jobs fit you best."
      >
        <PageTabs tabs={TABS} activeTab={tab} onTabChange={setTab} />
      </PageHeader>
      <div className="flex-1 overflow-y-auto">
        {tooEarly && (tab === 'analytics' || tab === 'quality') ? (
          <EmptyState
            icon={BarChart3}
            title="Insights appear after you apply to a few jobs"
            description="Once you've applied or emailed a few people, this page shows which jobs fit you best and which emails get replies."
            action={{ label: 'Find jobs', to: '/find', icon: Search, primary: true }}
          />
        ) : (<>
        {tab === 'analytics' && <EmailAnalytics />}
        {tab === 'quality' && <QualityDashboard />}
        </>)}
        {tab === 'overview' && <Overview />}
        {tab === 'skills' && <SkillsIntelligence />}
        {tab === 'market' && <Navigate to="/market" replace />}
      </div>
    </div>
  )
}
