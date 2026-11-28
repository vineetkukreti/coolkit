import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Search } from 'lucide-react'
import { api } from '../lib/api'
import { useCapabilities } from '../lib/capabilities'
import { useJourney } from '../lib/journey'
import { useAuth } from '../lib/auth'
import Button from '../components/ui/Button'
import { FOCUS_RING } from '../components/ui/Button'
import GettingStarted from '../components/today/GettingStarted'
import NextActions from '../components/today/NextActions'
import { FunnelMini, WeeklyGoal, CopilotTip } from '../components/today/TodaySide'

// Today (design frame 01): "what do I do now?" Stat strip, a dominant ranked
// Next-actions feed, and a narrow side column. Empty accounts get the journey.

function Stat({ label, value, sub, loading, tone }) {
  return (
    <div className="bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] px-5 py-4">
      <p className="text-[13px] text-text-secondary">{label}</p>
      {loading
        ? <div className="h-[34px] w-16 mt-1 rounded-sm bg-surface-2 motion-safe:animate-pulse" aria-hidden="true" />
        : <p className={`text-[28px] leading-[34px] font-semibold tracking-[-0.02em] tabular-nums mt-1 ${tone || 'text-text-primary'}`}>{value}</p>}
      {sub && <p className="text-xs text-text-tertiary mt-0.5">{sub}</p>}
    </div>
  )
}

export default function Dashboard() {
  const navigate = useNavigate()
  const { user } = useAuth()
  const caps = useCapabilities()
  const journey = useJourney()
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => { caps.refresh() }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api.getTodaySummary().then(setSummary).catch((e) => setError(e.message || 'Request failed'))
  }, [])

  const loading = !summary && !error
  const hasActivity = !!summary && (summary.funnel || []).some((f) => f.count > 0)
  const showJourney = !journey.complete && !journey.dismissed
  const firstName = (user?.name || '').trim().split(/\s+/)[0]

  return (
    <div className="min-h-screen bg-bg px-8 py-8 flex flex-col gap-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl leading-8 font-semibold tracking-[-0.015em] text-text-primary">
            {firstName ? `Today, ${firstName}` : 'Today'}
          </h1>
          <p className="text-sm text-text-secondary mt-1">
            {showJourney && !hasActivity ? 'Your job search in 6 steps. Start with the highlighted one.' : 'What needs you now, ranked.'}
          </p>
          {journey.dismissed && !journey.complete && (
            <button type="button" onClick={() => journey.dismiss(false)}
              className={`mt-1 text-[13px] text-text-secondary underline underline-offset-2 hover:text-text-primary rounded-sm ${FOCUS_RING}`}>
              Show guide
            </button>
          )}
        </div>
        {showJourney
          ? <Button variant="ghost" onClick={() => journey.dismiss(true)}>Hide guide</Button>
          : !hasActivity && <Button variant="primary" icon={Search} onClick={() => navigate('/find?tab=search')}>Find jobs</Button>}
      </header>

      {showJourney && <GettingStarted journey={journey} caps={caps} />}

      {/* New users mid-guide see only the guide; the workspace appears once there's activity. */}
      {(!showJourney || hasActivity || loading) && (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4" aria-busy={loading || undefined}>
            <Stat label="Active applications" loading={loading} value={summary?.active_applications ?? '—'} />
            <Stat label="Response rate" loading={loading}
              value={summary?.response_rate == null ? '—' : `${summary.response_rate}%`}
              sub={summary?.response_rate == null ? 'No applications yet' : 'Replied, interviewed or decided'} />
            <Stat label="Interviews scheduled" loading={loading} value={summary?.interviews_scheduled ?? '—'} />
            <Stat label="Follow-ups overdue" loading={loading} value={summary?.followups_overdue ?? '—'}
              tone={summary?.followups_overdue > 0 ? 'text-warning' : undefined}
              sub={summary?.followups_overdue > 0 ? 'No reply after 7 days' : undefined} />
          </div>
          {error && (
            <p role="alert" className="rounded-md bg-danger-bg text-danger text-[13px] px-3 py-3">
              Couldn't load your numbers: {error}
            </p>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_320px] gap-6 items-start">
            <NextActions />
            <aside className="flex flex-col gap-4" aria-label="Progress">
              <FunnelMini funnel={summary?.funnel} loading={loading} />
              <WeeklyGoal />
              <CopilotTip summary={summary} />
            </aside>
          </div>
        </>
      )}
    </div>
  )
}
