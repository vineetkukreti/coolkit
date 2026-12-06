import { useState, useEffect, useRef } from 'react'
import { Play, Square, Zap, Target, CheckCircle, XCircle, Clock, TrendingUp, Eye, Send, SkipForward, ExternalLink } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import AutopilotCard from '../components/AutopilotCard'

const SOURCE_STYLE = {
  bank: ['Your answer', 'text-success'],
  profile: ['Profile', 'text-success'],
  ai: ['AI — check', 'text-warning'],
  missing: ['Not answered', 'text-danger'],
}

function ReviewCard({ review, onDecide, busy }) {
  const { job, filled = [], needs_attention: needsAttention } = review
  return (
    <div className="bg-bg-secondary border-2 border-accent rounded-2xl p-5 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wide text-accent flex items-center gap-1.5"><Eye size={12} /> Waiting for your review</div>
          <div className="text-lg font-semibold text-fg-primary mt-1">{job.title} <span className="text-fg-muted font-normal">at {job.company}</span></div>
          {job.url && (
            <a href={job.url} target="_blank" rel="noreferrer" className="text-xs text-accent inline-flex items-center gap-1 mt-0.5">
              View job <ExternalLink size={11} />
            </a>
          )}
        </div>
        <div className="flex gap-2 shrink-0">
          <button onClick={() => onDecide('submit')} disabled={busy}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-accent text-on-accent text-sm font-semibold disabled:opacity-50">
            <Send size={14} /> Submit
          </button>
          <button onClick={() => onDecide('skip')} disabled={busy}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-border text-sm text-fg-muted hover:text-fg-primary disabled:opacity-50">
            <SkipForward size={14} /> Skip
          </button>
        </div>
      </div>
      <p className="text-xs text-fg-muted">
        The form is open in the coolkit browser window. Fix anything there, then click Submit here.
        {needsAttention > 0 && <b className="text-warning"> {needsAttention} answer{needsAttention > 1 ? 's' : ''} need a look.</b>}
      </p>
      {filled.length > 0 && (
        <div className="divide-y divide-border border border-border rounded-xl overflow-hidden">
          {filled.map((f, i) => {
            const [label, cls] = SOURCE_STYLE[f.source] || [f.source, 'text-fg-muted']
            return (
              <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-3 px-3 py-2 text-sm">
                <span className="text-fg-secondary">{f.question}</span>
                <span className="text-fg-primary break-words">{f.answer || '—'}</span>
                <span className={`text-xs font-medium ${cls}`}>{label}</span>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}

export default function AutoApply() {
  const [status, setStatus] = useState(null)
  const { toast } = useToast()
  const [quota, setQuota] = useState(null)
  const [maxApps, setMaxApps] = useState(30)
  const [deciding, setDeciding] = useState(false)
  const [loading, setLoading] = useState(false)
  const logRef = useRef(null)

  const fetchStatus = async () => {
    try {
      const [statusRes, quotaRes] = await Promise.all([
        api.getAutoApplyStatus(),
        api.getAutoApplyQuota(),
      ])
      setStatus(statusRes)
      setQuota(quotaRes)
    } catch (e) {
      toast({ type: 'error', title: 'Request failed', description: e.message })
    }
  }

  useEffect(() => {
    fetchStatus()
    const interval = setInterval(fetchStatus, 3000)
    return () => clearInterval(interval)
  }, [])

  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight
    }
  }, [status?.log])

  const handleStart = async () => {
    setLoading(true)
    try {
      const res = await api.startAutoApply({ max_applications: maxApps })
      if (res?.status === 'error') {
        toast({ type: 'error', title: "Couldn't start auto-apply", description: res.message })
      } else if (res?.warning) {
        toast({ type: 'info', title: 'Heads up', description: res.warning })
      }
      setTimeout(fetchStatus, 1000)
    } catch (e) {
      toast({ type: 'error', title: 'Request failed', description: e.message })
    }
    setLoading(false)
  }

  const handleDecision = async (decision) => {
    setDeciding(true)
    try {
      const res = await api.reviewAutoApply(decision)
      if (res?.status === 'error') {
        toast({ type: 'error', title: "Couldn't send your decision", description: res.message })
      }
      setTimeout(fetchStatus, 1000)
    } catch (e) {
      toast({ type: 'error', title: 'Request failed', description: e.message })
    }
    setDeciding(false)
  }

  const handleStop = async () => {
    setLoading(true)
    try {
      const res = await api.stopAutoApply()
      if (res?.status === 'error') {
        toast({ type: 'error', title: "Couldn't stop auto-apply", description: res.message })
      }
      setTimeout(fetchStatus, 1000)
    } catch (e) {
      toast({ type: 'error', title: 'Request failed', description: e.message })
    }
    setLoading(false)
  }

  const isRunning = status?.running
  const progress = status?.progress || {}
  const quotaData = quota?.quota || {}
  const statsData = quota?.stats || {}

  const appliedToday = quotaData.applied || 0
  const targetToday = quotaData.target || 500
  const progressPct = targetToday > 0 ? Math.min(100, Math.round((appliedToday / targetToday) * 100)) : 0

  const hasLog = status?.log && status.log.length > 0

  return (
    <div className="p-6 md:p-8 space-y-5">
      <AutopilotCard />
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold text-fg-primary flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-accent-bg flex items-center justify-center">
              <Zap size={16} className="text-accent" />
            </div>
            Auto-Apply Engine
          </h2>
          <p className="text-sm text-fg-muted mt-1 ml-[42px]">
            Fills each application and waits for your OK before submitting
          </p>
        </div>
        <div className="flex items-center gap-3">
          {!isRunning ? (
            <>
              <div className="flex items-center gap-2">
                <label className="text-xs text-fg-muted">Target:</label>
                <input
                  type="number"
                  value={maxApps}
                  onChange={e => setMaxApps(Math.max(1, parseInt(e.target.value) || 1))}
                  className="w-20 px-2.5 py-1.5 bg-bg-tertiary border border-border rounded-lg text-sm text-fg-primary
                    focus:outline-none focus:ring-1 focus:ring-accent"
                />
              </div>
              <button
                onClick={handleStart}
                disabled={loading}
                className="flex items-center gap-2 px-5 py-2.5 bg-accent hover:bg-accent-hover text-on-accent rounded-xl
                  text-sm font-semibold transition-colors disabled:opacity-50"
              >
                <Play size={14} />
                Start Auto-Apply
              </button>
            </>
          ) : (
            <button
              onClick={handleStop}
              disabled={loading}
              className="flex items-center gap-2 px-5 py-2.5 bg-danger/10 hover:bg-danger/20 text-danger
                rounded-xl text-sm font-semibold border border-danger/20 transition-colors disabled:opacity-50"
            >
              <Square size={14} />
              Stop Engine
            </button>
          )}
        </div>
      </div>

      {status?.pending_review && (
        <ReviewCard review={status.pending_review} onDecide={handleDecision} busy={deciding} />
      )}

      {/* Stats Cards */}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
        {[
          { label: 'Applied Today', value: appliedToday, icon: CheckCircle, iconBg: 'bg-success-bg', iconColor: 'text-success', valueColor: 'text-fg-primary' },
          { label: 'Failed', value: quotaData.failed || 0, icon: XCircle, iconBg: 'bg-danger-bg', iconColor: 'text-danger', valueColor: 'text-fg-primary' },
          { label: 'Skipped', value: quotaData.skipped || 0, icon: Clock, iconBg: 'bg-warning-bg', iconColor: 'text-warning', valueColor: 'text-fg-primary' },
          { label: 'All-Time Total', value: statsData.total || 0, icon: TrendingUp, iconBg: 'bg-accent-bg', iconColor: 'text-accent', valueColor: 'text-fg-primary' },
        ].map(({ label, value, icon: Icon, iconBg, iconColor, valueColor }) => (
          <div key={label} className="bg-bg-secondary border border-border rounded-2xl p-5 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="text-sm text-fg-muted font-medium">{label}</span>
              <div className={`w-8 h-8 rounded-lg ${iconBg} flex items-center justify-center`}>
                <Icon size={15} className={iconColor} />
              </div>
            </div>
            <p className={`text-4xl font-bold font-mono ${valueColor}`}>{value}</p>
          </div>
        ))}
      </div>

      {/* Daily Quota Progress */}
      <div className="bg-bg-secondary border border-border rounded-2xl p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-fg-primary flex items-center gap-2">
            <Target size={14} className="text-accent" />
            Daily Quota
          </h3>
          <span className="text-sm font-mono font-semibold text-accent">
            {appliedToday} <span className="text-fg-muted font-normal">/ {targetToday}</span>
          </span>
        </div>
        <div className="w-full h-2 bg-bg-tertiary rounded-full overflow-hidden">
          <div
            className="h-full bg-accent rounded-full transition-all duration-500"
            style={{ width: `${progressPct}%` }}
          />
        </div>
        <div className="flex items-center justify-between text-xs text-fg-muted">
          <span>{progressPct}% complete</span>
          <span>{targetToday - appliedToday} remaining</span>
        </div>
      </div>

      {/* Current Job */}
      {isRunning && progress.current_job && (
        <div className="bg-accent-bg/40 border border-accent/20 rounded-2xl p-4 flex items-center gap-4">
          <div className="w-10 h-10 rounded-xl bg-accent/10 border border-accent/20 flex items-center justify-center shrink-0">
            <Zap size={16} className="text-accent animate-pulse" />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-accent mb-0.5">Currently Applying</p>
            <p className="text-sm text-fg-primary font-medium truncate">
              {progress.current_job.title} at {progress.current_job.company}
            </p>
          </div>
          <span className="text-xs text-fg-muted bg-bg-tertiary px-2.5 py-1 rounded-lg shrink-0">
            {progress.current_job.method?.replace('_', ' ')}
          </span>
        </div>
      )}

      {/* Activity Log */}
      <div className="bg-bg-secondary border border-border rounded-2xl overflow-hidden">
        <div className="flex items-center justify-between px-5 py-3 border-b border-border">
          <span className="text-sm font-semibold text-fg-primary">Activity Log</span>
          {isRunning && (
            <span className="flex items-center gap-1.5 text-xs font-medium text-success bg-success-bg px-2 py-0.5 rounded-full">
              <span className="w-1.5 h-1.5 rounded-full bg-success animate-pulse inline-block" />
              Live
            </span>
          )}
        </div>
        <div
          ref={logRef}
          className={`overflow-y-auto px-5 py-3 font-mono text-xs space-y-1 ${hasLog ? 'max-h-72' : ''}`}
        >
          {hasLog ? (status.log.map((entry, i) => {
            const color = entry.type === 'applied' ? 'text-success'
              : entry.type === 'failed' ? 'text-danger'
              : entry.type === 'error' ? 'text-danger'
              : entry.type === 'needs_attention' ? 'text-warning'
              : entry.type === 'info' ? 'text-accent'
              : entry.type === 'done' ? 'text-success'
              : 'text-fg-muted'

            const time = entry.time?.split('T')[1]?.split('.')[0] || ''

            return (
              <div key={i} className={`${color} leading-relaxed py-0.5`}>
                <span className="text-fg-muted/40 mr-2">{time}</span>
                {entry.type === 'applied' && `Applied: ${entry.job} at ${entry.company} (${entry.method})`}
                {entry.type === 'failed' && `Failed: ${entry.job} at ${entry.company} — ${entry.error}`}
                {entry.type === 'info' && entry.message}
                {entry.type === 'done' && entry.message}
                {entry.type === 'error' && entry.message}
                {entry.type === 'skip' && `Skipped: ${entry.job || ''}${entry.company ? ` at ${entry.company}` : ''} (${entry.reason})`}
                {entry.type === 'needs_attention' && `Needs you: ${entry.job} at ${entry.company}: ${entry.error} (kept in queue)`}
                {entry.type === 'pending' && `Opened: ${entry.job} at ${entry.company} (${entry.method}, finish on the site)`}
                {entry.type === 'skipped' && `Already handled: ${entry.job} at ${entry.company}`}
              </div>
            )
          })) : (
            <div className="flex flex-col items-center gap-2 py-8">
              <div className="w-10 h-10 rounded-xl bg-bg-tertiary flex items-center justify-center">
                <Play size={16} className="text-fg-muted" />
              </div>
              <p className="text-sm text-fg-muted">No activity yet</p>
              <p className="text-xs text-fg-muted/60">Start auto-apply to see logs here</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
