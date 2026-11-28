import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { User, Target, Plug, Mail, Cpu, Radar, Bell, CreditCard, Shield, Bot } from 'lucide-react'
import { api } from '../lib/api'
import { Skeleton, ErrorState } from '../components/ui/States'
import { FOCUS } from '../components/settings/ui'
import ProfileSection from '../components/settings/ProfileSection'
import JobPreferencesSection from '../components/settings/JobPreferencesSection'
import IntegrationsSection from '../components/settings/IntegrationsSection'
import EmailSection from '../components/settings/EmailSection'
import AIModelsSection from '../components/settings/AIModelsSection'
import SourcesSection from '../components/settings/SourcesSection'
import { NotificationsSection, PlanSection, PrivacySection } from '../components/settings/MiscSections'

const SECTIONS = [
  { key: 'profile', label: 'Profile', icon: User },
  { key: 'preferences', label: 'Job preferences', icon: Target },
  { key: 'integrations', label: 'Integrations', icon: Plug },
  { key: 'email', label: 'Email & sending', icon: Mail },
  { key: 'ai', label: 'AI models', icon: Cpu },
  { key: 'sources', label: 'Sources', icon: Radar },
  { key: 'notifications', label: 'Notifications', icon: Bell },
  { key: 'plan', label: 'Plan & billing', icon: CreditCard },
  { key: 'privacy', label: 'Privacy & data', icon: Shield },
]
// Old ?tab= links keep working.
const LEGACY = { search: 'preferences', advanced: 'privacy' }
// Long-form ?section= aliases used by guide links.
const ALIASES = { 'job-preferences': 'preferences', 'email-sending': 'email', 'ai-models': 'ai' }
const NEEDS_SETTINGS = new Set(['profile', 'email', 'ai'])

export default function Settings() {
  const [params, setParams] = useSearchParams()
  const requested = params.get('section') || LEGACY[params.get('tab')] || params.get('tab') || 'profile'
  const raw = ALIASES[requested] || requested
  const section = SECTIONS.some((s) => s.key === raw) ? raw : 'profile'

  const [all, setAll] = useState(null)
  const [loadErr, setLoadErr] = useState('')
  const dirtyRef = useRef(false)
  const onDirtyChange = useCallback((d) => { dirtyRef.current = d }, [])

  const loadAll = useCallback(async () => {
    setLoadErr('')
    try { setAll(await api.getAllSettings()) } catch (e) { setLoadErr(e.message) }
  }, [])
  useEffect(() => { loadAll() }, [loadAll])

  const go = useCallback((key) => {
    if (key === section) return
    if (dirtyRef.current && !window.confirm('You have unsaved changes. Leave this section and discard them?')) return
    dirtyRef.current = false
    setParams({ section: key }, { replace: false })
  }, [section, setParams])

  let body
  if (NEEDS_SETTINGS.has(section) && !all) {
    body = loadErr
      ? <ErrorState title="Couldn't load your settings" description={loadErr} onRetry={loadAll} />
      : <Skeleton rows={6} height={56} label="Loading settings…" />
  } else {
    switch (section) {
      case 'profile': body = <ProfileSection initial={all.profile} onDirtyChange={onDirtyChange} />; break
      case 'preferences': body = <JobPreferencesSection onDirtyChange={onDirtyChange} />; break
      case 'integrations': body = <IntegrationsSection onNavigate={go} />; break
      case 'email': body = <EmailSection smtp={all.smtp} imap={all.imap} onDirtyChange={onDirtyChange} />; break
      case 'ai': body = <AIModelsSection nvidia={all.nvidia} gemini={all.gemini} />; break
      case 'sources': body = <SourcesSection onDirtyChange={onDirtyChange} onNavigate={go} />; break
      case 'notifications': body = <NotificationsSection />; break
      case 'plan': body = <PlanSection />; break
      default: body = <PrivacySection />
    }
  }

  return (
    <div className="min-h-screen bg-bg text-text-primary px-4 md:px-6 py-8 font-sans">
      <h1 className="text-2xl font-semibold tracking-[-0.015em] mb-6">Settings</h1>
      <div className="flex flex-col md:flex-row gap-6 md:gap-8">
        <nav aria-label="Settings sections" className="md:w-56 shrink-0">
          <ul className="flex md:flex-col gap-1 overflow-x-auto md:overflow-visible pb-2 md:pb-0 md:sticky md:top-6">
            {SECTIONS.map(({ key, label, icon: Icon }) => {
              const active = key === section
              return (
                <li key={key} className="shrink-0">
                  <button
                    type="button"
                    onClick={() => go(key)}
                    aria-current={active ? 'page' : undefined}
                    className={`w-full flex items-center gap-2.5 h-8 px-2.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors ${FOCUS} ${active ? 'bg-surface-2 text-text-primary' : 'text-text-secondary hover:text-text-primary hover:bg-surface-2'}`}
                  >
                    <Icon size={16} aria-hidden="true" className={active ? 'text-accent' : ''} />
                    {label}
                  </button>
                </li>
              )
            })}
            <li className="shrink-0 md:mt-2 md:pt-2 md:border-t md:border-border-subtle">
              <Link to="/agents" className={`w-full flex items-center gap-2.5 h-8 px-2.5 rounded-md text-sm font-medium whitespace-nowrap text-text-secondary hover:text-text-primary hover:bg-surface-2 ${FOCUS}`}>
                <Bot size={16} aria-hidden="true" />
                Agent hub
              </Link>
            </li>
          </ul>
        </nav>
        <div className="flex-1 min-w-0 max-w-3xl" key={section}>{body}</div>
      </div>
    </div>
  )
}
