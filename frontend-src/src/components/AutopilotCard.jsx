import { useEffect, useState } from 'react'
import { Bot, Play } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from './Toast'

const CHANNELS = [
  { id: 'naukri', label: 'Naukri' },
  { id: 'linkedin', label: 'LinkedIn Easy Apply' },
  { id: 'email', label: 'Cold emails to recruiters' },
]

export default function AutopilotCard() {
  const { toast } = useToast()
  const [data, setData] = useState(null)
  const [saving, setSaving] = useState(false)

  const load = async () => {
    try { setData(await api.getAutopilot()) } catch (e) { /* owner-only or offline: hide card */ setData(false) }
  }
  useEffect(() => {
    load()
    const t = setInterval(load, 15000)
    return () => clearInterval(t)
  }, [])

  if (!data) return null
  const cfg = data.config

  const save = async (patch) => {
    setSaving(true)
    try {
      const res = await api.saveAutopilot(patch)
      if (res?.status === 'error') toast({ type: 'error', title: 'Not saved', description: res.message })
      else { setData({ ...data, config: res.config }); toast({ type: 'success', title: 'Autopilot updated' }) }
    } catch (e) {
      toast({ type: 'error', title: 'Not saved', description: e.message })
    }
    setSaving(false)
  }

  const runNow = async () => {
    try {
      const res = await api.runAutopilotNow()
      if (res?.status === 'error') toast({ type: 'error', title: 'Could not start', description: res.message })
      else toast({ type: 'info', title: 'Autopilot started', description: 'Scraping, then applying. A summary email follows.' })
      setTimeout(load, 1500)
    } catch (e) {
      toast({ type: 'error', title: 'Could not start', description: e.message })
    }
  }

  const toggleChannel = (id) => {
    const set = new Set(cfg.channels)
    set.has(id) ? set.delete(id) : set.add(id)
    save({ channels: [...set] })
  }

  const last = cfg.last_run
  return (
    <div className="rounded-xl border border-border bg-bg-secondary p-4 space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Bot size={16} className="text-accent" />
          <h3 className="text-sm font-semibold text-fg">Autopilot</h3>
          <span className="text-xs text-fg-muted">
            {data.running ? `running (${data.phase})` : cfg.enabled ? `next run ${data.next_run}` : 'off'}
          </span>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={runNow} disabled={data.running} className="flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg border border-border text-fg hover:bg-bg-tertiary disabled:opacity-50">
            <Play size={12} /> Run now
          </button>
          <label className="flex items-center gap-2 text-xs text-fg cursor-pointer">
            <input type="checkbox" checked={cfg.enabled} disabled={saving} onChange={(e) => save({ enabled: e.target.checked })} />
            Run daily
          </label>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 text-xs">
        <label className="flex flex-col gap-1 text-fg-muted">
          Time each day
          <input type="time" value={cfg.run_at} disabled={saving} onChange={(e) => save({ run_at: e.target.value })}
            className="bg-bg-tertiary border border-border rounded-md px-2 py-1 text-fg" />
        </label>
        <label className="flex flex-col gap-1 text-fg-muted">
          Max applications per day (1-40)
          <input type="number" min={1} max={40} defaultValue={cfg.max_applications} disabled={saving}
            onBlur={(e) => { const v = parseInt(e.target.value, 10); if (v && v !== cfg.max_applications) save({ max_applications: v }) }}
            className="bg-bg-tertiary border border-border rounded-md px-2 py-1 text-fg" />
        </label>
      </div>

      <div className="flex flex-wrap gap-3 text-xs">
        {CHANNELS.map((c) => (
          <label key={c.id} className="flex items-center gap-1.5 text-fg cursor-pointer">
            <input type="checkbox" checked={cfg.channels.includes(c.id)} disabled={saving} onChange={() => toggleChannel(c.id)} />
            {c.label}
          </label>
        ))}
        <label className="flex items-center gap-1.5 text-fg cursor-pointer">
          <input type="checkbox" checked={cfg.email_report} disabled={saving} onChange={(e) => save({ email_report: e.target.checked })} />
          Email me a summary
        </label>
      </div>

      <p className="text-xs text-fg-muted">
        Unattended runs only send answers from your answer bank and profile. Questions it can't answer are kept for you.
        Your PC must stay on with the app running.
      </p>

      {last && (
        <div className="text-xs text-fg-muted border-t border-border pt-2">
          Last run {last.finished_at?.replace('T', ' ').slice(0, 16) || last.started_at?.replace('T', ' ').slice(0, 16)}:
          {' '}{last.error ? <span className="text-danger">error: {last.error}</span>
            : <>applied {last.applied ?? 0}, failed {last.failed ?? 0}, needs you {last.needs_attention ?? 0}</>}
          {last.notes?.length > 0 && <div className="text-warning mt-1">{last.notes.join(' · ')}</div>}
        </div>
      )}
    </div>
  )
}
