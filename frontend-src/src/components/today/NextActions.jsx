import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Reply, Clock, Sparkles, CalendarClock, AlertTriangle, ListChecks, ArrowRight } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import Button, { buttonClass, FOCUS_RING } from '../ui/Button'
import Badge from '../ui/Badge'
import { Skeleton, EmptyState, ErrorState } from '../ui/States'
import { cardClass } from '../ui/Card'

// Today's dominant region: one ranked list, one action per row.
const FILTERS = [
  { key: 'all', label: 'All' },
  { key: 'followups', label: 'Follow-ups' },
  { key: 'apply', label: 'Apply' },
  { key: 'prep', label: 'Prep' },
]

const KIND = {
  reply: { icon: Reply, label: 'Reply', tone: 'info' },
  followup: { icon: Clock, label: 'Follow-up due', tone: 'warning' },
  stale: { icon: AlertTriangle, label: 'Stale', tone: 'warning' },
  apply: { icon: Sparkles, label: 'High fit', tone: 'success' },
  prep: { icon: CalendarClock, label: 'Interview', tone: 'interview' },
}

const EMPTY_COPY = {
  all: ['Nothing needs you right now', 'New replies, due follow-ups and strong job matches will show up here.'],
  followups: ['No follow-ups due', 'Applications get a follow-up nudge after 7 days without a reply.'],
  apply: ['No new high-fit jobs', 'Search in Discover to find roles that match your profile.'],
  prep: ['No interviews to prepare for', 'Move an application to Interviewing and its prep shows up here.'],
}

function ago(days) {
  if (!days) return 'today'
  return days === 1 ? '1 day ago' : `${days} days ago`
}

function ActionRow({ item, onPrimary, busy }) {
  const k = KIND[item.kind] || KIND.stale
  const Icon = k.icon
  const meta = [item.company, item.role && item.role !== item.title ? item.role : null].filter(Boolean).join(' · ')
  return (
    <li className="flex items-center gap-3 px-5 py-3 min-h-[52px]">
      <Icon size={16} aria-hidden="true" className="text-text-secondary shrink-0" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 min-w-0">
          {item.lead_id ? (
            <Link to={`/pipeline/${item.lead_id}`} className={`text-sm font-medium text-text-primary truncate hover:underline rounded-sm ${FOCUS_RING}`}>
              {item.title}
            </Link>
          ) : (
            <span className="text-sm font-medium text-text-primary truncate">{item.title}</span>
          )}
          <Badge tone={k.tone}>{k.label}</Badge>
        </div>
        <p className="text-[13px] leading-[18px] text-text-tertiary truncate">
          {[meta, item.detail, ago(item.age_days)].filter(Boolean).join(' · ')}
        </p>
      </div>
      <Button size="sm" variant="secondary" loading={busy} onClick={() => onPrimary(item)}
        aria-label={`${item.action.label}: ${item.title}`}>
        {item.action.label}
      </Button>
    </li>
  )
}

export default function NextActions() {
  const navigate = useNavigate()
  const { toast } = useToast()
  const [params, setParams] = useSearchParams()
  const group = FILTERS.some((f) => f.key === params.get('next')) ? params.get('next') : 'all'
  const [state, setState] = useState({ loading: true, error: null, actions: [], counts: {} })
  const [busyId, setBusyId] = useState(null)

  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }))
    try {
      const r = await api.getNextActions('all')
      setState({ loading: false, error: null, actions: r.actions || [], counts: r.counts || {} })
    } catch (e) {
      setState({ loading: false, error: e.message || 'Request failed', actions: [], counts: {} })
    }
  }, [])
  useEffect(() => { load() }, [load])

  const setGroup = (g) => {
    const next = new URLSearchParams(params)
    if (g === 'all') next.delete('next'); else next.set('next', g)
    setParams(next, { replace: true })
  }

  const onPrimary = async (item) => {
    if (item.action.type !== 'prepare') { navigate(item.action.to); return }
    setBusyId(item.id)
    try {
      const r = await api.prepareApplication(item.job)
      navigate(`/studio/${r.lead_id}`)
    } catch (e) {
      toast({ type: 'error', title: "Couldn't start the application", description: e.message })
      setBusyId(null)
    }
  }

  const shown = group === 'all' ? state.actions : state.actions.filter((a) => a.group === group)
  const [emptyTitle, emptyText] = EMPTY_COPY[group]

  return (
    <section aria-labelledby="next-actions-h" className={cardClass('', false)}>
      <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3">
        <h2 id="next-actions-h" className="text-lg leading-[26px] font-semibold text-text-primary">Next actions</h2>
        <div role="group" aria-label="Filter actions" className="flex gap-1.5">
          {FILTERS.map((f) => {
            const n = f.key === 'all' ? state.counts.all : state.counts[f.key]
            const on = group === f.key
            return (
              <button key={f.key} type="button" aria-pressed={on} onClick={() => setGroup(f.key)}
                className={`inline-flex items-center gap-1.5 h-6 px-2 rounded-md text-xs font-medium ${FOCUS_RING} ${
                  on ? 'bg-accent-subtle text-text-primary' : 'bg-surface-2 text-text-secondary hover:text-text-primary'}`}>
                {f.label}
                {n > 0 && <span className="tabular-nums">{n}</span>}
              </button>
            )
          })}
        </div>
      </div>
      <div className="border-t border-border-subtle" aria-busy={state.loading || undefined}>
        {state.loading ? (
          <div className="p-5"><Skeleton rows={5} height={44} label="Loading next actions…" /></div>
        ) : state.error ? (
          <ErrorState title="Couldn't load next actions" description={state.error} onRetry={load} />
        ) : shown.length === 0 ? (
          <EmptyState icon={ListChecks} title={emptyTitle} description={emptyText}
            action={group === 'all' || group === 'apply'
              ? <Link to="/find?tab=search" className={buttonClass({ variant: 'secondary' })}>Find jobs <ArrowRight size={16} aria-hidden="true" /></Link>
              : null} />
        ) : (
          <ul className="divide-y divide-border-subtle">
            {shown.map((a) => <ActionRow key={a.id} item={a} onPrimary={onPrimary} busy={busyId === a.id} />)}
          </ul>
        )}
      </div>
    </section>
  )
}
