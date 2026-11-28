import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Pencil, Lightbulb } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import Card from '../ui/Card'
import Button, { FOCUS_RING } from '../ui/Button'
import { Skeleton, ErrorState } from '../ui/States'

const GOAL_LABEL = { applications: 'Applications', outreach: 'Outreach emails', followups: 'Follow-ups' }

/** Funnel as labelled horizontal bars; the stage with the biggest drop-off is highlighted. */
export function FunnelMini({ funnel, loading }) {
  if (loading) return <Card title="Funnel"><Skeleton rows={5} height={20} /></Card>
  const rows = funnel || []
  const max = Math.max(1, ...rows.map((r) => r.count))
  // Highlight the largest relative drop between consecutive stages: where to focus.
  let focus = -1, worst = 0
  rows.forEach((r, i) => {
    if (i === 0 || !rows[i - 1].count) return
    const drop = 1 - r.count / rows[i - 1].count
    if (drop > worst) { worst = drop; focus = i }
  })
  return (
    <Card title="Funnel" action={<Link to="/pipeline" className={`text-[13px] text-text-secondary hover:text-text-primary underline underline-offset-2 rounded-sm ${FOCUS_RING}`}>Pipeline</Link>}>
      <ul className="flex flex-col gap-2.5">
        {rows.map((r, i) => (
          <li key={r.stage} className="grid grid-cols-[72px_1fr_32px] items-center gap-2 text-[13px]">
            <span className="text-text-secondary">{r.label}</span>
            <span className="h-2 rounded-sm bg-surface-2 overflow-hidden" aria-hidden="true">
              <span className="block h-full rounded-sm" style={{
                width: `${(100 * r.count) / max}%`,
                background: i === focus ? 'var(--chart-1)' : 'var(--chart-3)',
              }} />
            </span>
            <span className="text-right tabular-nums text-text-primary">{r.count}</span>
          </li>
        ))}
      </ul>
      {focus > 0 && (
        <p className="text-xs text-text-secondary mt-3">Biggest drop: {rows[focus - 1].label} to {rows[focus].label}.</p>
      )}
    </Card>
  )
}

export function WeeklyGoal() {
  const { toast } = useToast()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({})
  const [saving, setSaving] = useState(false)

  const load = () => {
    setError(null)
    api.getGoals().then(setData).catch((e) => setError(e.message || 'Request failed'))
  }
  useEffect(load, [])

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const body = Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Math.max(0, parseInt(v, 10) || 0)]))
      setData(await api.setGoals(body))
      setEditing(false)
      toast({ type: 'success', title: 'Weekly goal updated' })
    } catch (err) {
      toast({ type: 'error', title: "Couldn't save goal", description: err.message })
    } finally {
      setSaving(false)
    }
  }

  const goals = data?.goals || []
  return (
    <Card title="Weekly goal" action={!editing && data && (
      <Button size="sm" variant="ghost" icon={Pencil} onClick={() => {
        setDraft(Object.fromEntries(goals.map((g) => [g.metric, g.target]))); setEditing(true)
      }}>Edit</Button>
    )}>
      {error ? <ErrorState title="Couldn't load goals" description={error} onRetry={load} />
        : !data ? <Skeleton rows={3} height={28} />
        : editing ? (
          <form onSubmit={save} className="flex flex-col gap-3">
            {goals.map((g) => (
              <label key={g.metric} className="flex items-center justify-between gap-3 text-[13px] text-text-secondary">
                {GOAL_LABEL[g.metric] || g.metric}
                <input type="number" min={0} max={500} value={draft[g.metric] ?? ''} required
                  onChange={(e) => setDraft((d) => ({ ...d, [g.metric]: e.target.value }))}
                  className="w-20 h-8 px-2 text-right tabular-nums bg-surface border border-border rounded-md text-sm text-text-primary focus:outline-none focus:border-accent focus:shadow-[0_0_0_3px_var(--focus-ring)]" />
              </label>
            ))}
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
              <Button size="sm" type="submit" loading={saving}>Save</Button>
            </div>
          </form>
        ) : (
          <ul className="flex flex-col gap-3">
            {goals.map((g) => (
              <li key={g.metric}>
                <div className="flex justify-between text-[13px] mb-1">
                  <span className="text-text-secondary">{GOAL_LABEL[g.metric] || g.metric}</span>
                  <span className="tabular-nums text-text-primary">{g.done} / {g.target}</span>
                </div>
                <div className="h-1.5 rounded-sm bg-surface-2 overflow-hidden" role="progressbar"
                  aria-label={`${GOAL_LABEL[g.metric] || g.metric} progress`} aria-valuemin={0} aria-valuemax={g.target} aria-valuenow={g.done}>
                  <div className={`h-full rounded-sm ${g.pct >= 100 ? 'bg-success' : 'bg-text-tertiary'}`} style={{ width: `${g.pct}%` }} />
                </div>
              </li>
            ))}
            {data.streak_days > 0 && (
              <li className="text-xs text-text-secondary tabular-nums">{data.streak_days}-day streak</li>
            )}
          </ul>
        )}
    </Card>
  )
}

/** One deterministic tip from the user's own numbers; links to the Copilot tool that helps. */
export function CopilotTip({ summary }) {
  let tip = { text: 'Tailor your resume to each role. Matching the job’s keywords lifts reply rates.', to: '/ai-tools?tab=tailor-cv', cta: 'Check ATS match' }
  if (summary) {
    if (summary.followups_overdue > 0) {
      tip = { text: `${summary.followups_overdue} application${summary.followups_overdue === 1 ? ' is' : 's are'} waiting on a follow-up. A short, specific nudge often gets the first reply.`, to: '/ai-tools?tab=outreach', cta: 'Draft a follow-up' }
    } else if (summary.interviews_scheduled > 0) {
      tip = { text: 'You have interviews coming up. Practise with a mock interview for that role.', to: '/ai-tools?tab=mock-interview', cta: 'Start mock interview' }
    } else if (summary.response_rate !== null && summary.response_rate < 10 && summary.active_applications >= 10) {
      tip = { text: `Your response rate is ${summary.response_rate}%. Try fewer, more tailored applications.`, to: '/resume-builder', cta: 'Tailor a resume' }
    }
  }
  return (
    <Card title="Copilot tip">
      <div className="flex gap-2.5">
        <Lightbulb size={16} aria-hidden="true" className="text-text-secondary shrink-0 mt-0.5" />
        <div>
          <p className="text-sm text-text-primary">{tip.text}</p>
          <Link to={tip.to} className={`inline-block mt-2 text-[13px] font-medium text-text-primary underline underline-offset-2 rounded-sm ${FOCUS_RING}`}>{tip.cta}</Link>
        </div>
      </div>
    </Card>
  )
}
