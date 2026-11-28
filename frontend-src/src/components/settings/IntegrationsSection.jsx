import { useEffect, useState } from 'react'
import { Globe, Play, Square, LogIn, Loader2, CheckCircle2, AlertCircle } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, SectionHeader, StatusPill, BTN_PRIMARY, BTN_SECONDARY } from './ui'
import { Skeleton, ErrorState } from '../ui/States'

function LinkedInCard() {
  const { toast } = useToast()
  const [status, setStatus] = useState(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(null)

  const load = () => api.getBrowserStatus().then((s) => { setStatus(s); setErr('') }).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])

  async function act(fn, label) {
    setBusy(label)
    try { await fn(); await load() }
    catch (e) { toast({ title: 'Action failed', description: e.message, type: 'error' }) }
    finally { setBusy(null) }
  }

  const running = !!status?.running
  const loggedIn = !!status?.logged_in

  return (
    <Card title="LinkedIn" icon={Globe} badge={status && <StatusPill ok={running && loggedIn} okText="Connected" badText={running ? 'Not logged in' : 'Offline'} />}>
      {err ? <ErrorState title="Couldn't reach the browser service" description={err} onRetry={load} />
        : !status ? <Skeleton rows={1} height={52} label="Checking browser…" />
          : (
            <div className="space-y-4">
              <p className="text-sm text-text-secondary flex items-center gap-2" aria-live="polite">
                {running && loggedIn ? <CheckCircle2 size={14} aria-hidden="true" className="text-success" /> : <AlertCircle size={14} aria-hidden="true" className="text-warning" />}
                {running ? (loggedIn ? 'Session active. Ready to search and apply.' : 'Browser running but not logged in.') : 'Start the browser to search LinkedIn and apply.'}
              </p>
              <div className="flex flex-wrap gap-2">
                {!running ? (
                  <button type="button" className={BTN_PRIMARY} disabled={busy !== null} onClick={() => act(api.startBrowser, 'start')}>
                    {busy === 'start' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Play size={14} aria-hidden="true" />} Start browser
                  </button>
                ) : (
                  <>
                    {!loggedIn && (
                      <button type="button" className={BTN_PRIMARY} disabled={busy !== null} onClick={() => act(api.openLogin, 'login')}>
                        {busy === 'login' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <LogIn size={14} aria-hidden="true" />} Log in to LinkedIn
                      </button>
                    )}
                    <button type="button" className={BTN_SECONDARY} disabled={busy !== null} onClick={() => act(api.stopBrowser, 'stop')}>
                      {busy === 'stop' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Square size={14} aria-hidden="true" />} Stop browser
                    </button>
                  </>
                )}
              </div>
            </div>
          )}
    </Card>
  )
}

export default function IntegrationsSection({ onNavigate }) {
  return (
    <>
      <SectionHeader title="Integrations" description="Accounts coolkit connects to on your behalf." />
      <div className="space-y-6">
        <LinkedInCard />
        <Card>
          <p className="text-sm text-text-secondary">
            Mailbox and AI keys live in their own sections:{' '}
            <button type="button" className="text-text-primary underline hover:text-text-secondary" onClick={() => onNavigate('email')}>Email & sending</button>
            {' · '}
            <button type="button" className="text-text-primary underline hover:text-text-secondary" onClick={() => onNavigate('ai')}>AI models</button>
          </p>
        </Card>
      </div>
    </>
  )
}
