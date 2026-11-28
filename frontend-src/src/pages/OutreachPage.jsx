import { Mail, Building2, ClipboardPaste, ListOrdered, Settings as SettingsIcon } from 'lucide-react'
import PageTabs, { useTabState } from '../components/PageTabs'
import PageHeader from '../components/ui/PageHeader'
import { SetupRequired } from '../components/ui/States'
import { useCapabilities } from '../lib/capabilities'
import EmailOutreach from './EmailOutreach'
import StartupLeads from './StartupLeads'
import PasteOutreach from './PasteOutreach'
import Sequences, { OutreachKpis } from '../components/outreach/Sequences'

const TABS = [
  { key: 'sequences', label: 'Sequences', icon: ListOrdered },
  { key: 'email', label: 'Email people', icon: Mail },
  { key: 'leads', label: 'Companies', icon: Building2 },
  { key: 'paste', label: 'Paste a job post', icon: ClipboardPaste },
]

function NeedsMailbox() {
  return (
    <SetupRequired
      title="Connect your mailbox to send emails"
      description="Outreach is sent from your own email address so replies come back to you. Add your mailbox details once in Settings. Nothing is sent without your review."
      action={{ label: 'Connect mailbox', to: '/settings?section=email', icon: SettingsIcon }}
    />
  )
}

export default function OutreachPage() {
  const [tab, setTab] = useTabState('sequences')
  const caps = useCapabilities()
  const needsMailbox = !caps.loading && !caps.mailbox_configured

  return (
    <div className="flex flex-col h-full">
      <PageHeader
        title="Outreach"
        purpose="Email recruiters and hiring managers at the companies you're applying to."
      >
        <PageTabs tabs={TABS} activeTab={tab} onTabChange={setTab} />
      </PageHeader>
      <div className="flex-1 overflow-y-auto">
        {tab === 'sequences' && <><OutreachKpis />{needsMailbox ? <NeedsMailbox /> : <Sequences />}</>}
        {tab === 'email' && (needsMailbox ? <NeedsMailbox /> : <EmailOutreach />)}
        {tab === 'leads' && <StartupLeads />}
        {tab === 'paste' && <PasteOutreach />}
      </div>
    </div>
  )
}
