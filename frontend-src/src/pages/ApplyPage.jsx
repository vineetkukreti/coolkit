import { Zap, History, Settings as SettingsIcon, Search } from 'lucide-react'
import PageTabs, { useTabState } from '../components/PageTabs'
import PageHeader from '../components/ui/PageHeader'
import { SetupRequired } from '../components/ui/States'
import { useCapabilities } from '../lib/capabilities'
import AutoApply from './AutoApply'
import AppHistory from './AppHistory'

const TABS = [
  { key: 'engine', label: 'Apply for me', icon: Zap },
  { key: 'history', label: 'Applications', icon: History },
]

function EngineGate({ caps, onShowHistory }) {
  if (caps.loading) return null
  if (!caps.resume_uploaded || !caps.profile_complete) {
    const missing = [!caps.resume_uploaded && 'a resume', !caps.profile_complete && 'your job preferences'].filter(Boolean).join(' and ')
    return (
      <SetupRequired
        title="Finish your profile before applying"
        description={`Applications are filled in from your profile, so we need ${missing} first. Each application waits for your review before it's submitted.`}
        action={{
          label: !caps.resume_uploaded ? 'Upload resume' : 'Set job preferences',
          to: !caps.resume_uploaded ? '/settings?section=profile' : '/settings?section=preferences',
          icon: SettingsIcon,
        }}
      />
    )
  }
  if (!caps.browser_automation) {
    return (
      <SetupRequired
        title="Automatic applying isn't available on this account"
        description="Filling in application forms for you needs the coolkit desktop browser, which isn't set up for this account. You can still open jobs from Discover, apply on the company site, and mark them as applied."
        action={{ label: 'Find jobs', to: '/find', icon: Search }}
        secondaryAction={{ label: 'See my applications', onClick: onShowHistory }}
      />
    )
  }
  return <AutoApply />
}

export default function ApplyPage() {
  const [tab, setTab] = useTabState('engine')
  const caps = useCapabilities()

  return (
    <div className="flex flex-col h-full">
      <PageHeader
        title="Apply"
        purpose="We fill in applications for the jobs you saved. You review every one before it's submitted."
      >
        <PageTabs tabs={TABS} activeTab={tab} onTabChange={setTab} />
      </PageHeader>
      <div className="flex-1 overflow-y-auto">
        {tab === 'engine' && <EngineGate caps={caps} onShowHistory={() => setTab('history')} />}
        {tab === 'history' && <AppHistory />}
      </div>
    </div>
  )
}
