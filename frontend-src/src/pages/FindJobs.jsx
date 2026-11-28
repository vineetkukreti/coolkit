import { Search, Scan, Database } from 'lucide-react'
import PageTabs, { useTabState } from '../components/PageTabs'
import PageHeader from '../components/ui/PageHeader'
import { SetupRequired } from '../components/ui/States'
import { useCapabilities } from '../lib/capabilities'
import JobSearch from './JobSearch'
import Scraper from './Scraper'
import Posts from './Posts'

// Keys stay stable (?tab=search|scraper|posts); labels are plain language.
const TABS = [
  { key: 'search', label: 'Search', icon: Search },
  { key: 'scraper', label: 'Saved sources', icon: Scan },
  { key: 'posts', label: 'Job posts', icon: Database },
]

export default function FindJobs() {
  const [tab, setTab] = useTabState('search')
  const caps = useCapabilities()

  return (
    <div className="flex flex-col h-full">
      <PageHeader
        title="Discover"
        purpose="Jobs matched to your profile. Search job boards, then save the ones worth applying to."
      >
        <PageTabs tabs={TABS} activeTab={tab} onTabChange={setTab} />
      </PageHeader>
      <div className="flex-1 overflow-y-auto">
        {tab === 'search' && <JobSearch />}
        {tab === 'scraper' && (caps.loading ? null : caps.browser_automation ? <Scraper /> : (
          <SetupRequired
            title="Saved sources aren't available on this account"
            description="Collecting jobs from many sources in the background needs the coolkit desktop browser, which isn't set up for this account. Search covers LinkedIn, Naukri and Wellfound."
            action={{ label: 'Go to Search', icon: Search, onClick: () => setTab('search') }}
          />
        ))}
        {tab === 'posts' && <Posts />}
      </div>
    </div>
  )
}
