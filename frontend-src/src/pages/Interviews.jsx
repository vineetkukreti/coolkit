import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  CalendarClock, Plus, ChevronLeft, ChevronRight, CalendarDays, List, Download, Sparkles, MapPin, Users, Trash2, RefreshCw,
} from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import { Button, Input, Textarea, Select, PageHeader, Skeleton, EmptyState, ErrorState, Badge } from '../components/ui'
import { FOCUS_RING } from '../components/ui/Button'
import { Modal } from '../components/crm'

const TYPES = [
  { key: 'video', label: 'Video' }, { key: 'phone', label: 'Phone' }, { key: 'onsite', label: 'Onsite' },
  { key: 'technical', label: 'Technical' }, { key: 'take_home', label: 'Take-home' }, { key: 'other', label: 'Other' },
]
const typeLabel = (k) => TYPES.find((t) => t.key === k)?.label || k
const STATUS_TONE = { scheduled: 'interview', completed: 'success', cancelled: 'neutral' }

const DAY_START = 7
const DAY_END = 21
const HOUR_PX = 48

const pad = (n) => String(n).padStart(2, '0')
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const parseLocal = (s) => new Date(s.length === 10 ? `${s}T00:00` : s)

function weekStart(date) {
  const d = new Date(date)
  d.setHours(0, 0, 0, 0)
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7)) // Monday
  return d
}
const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x }
const fmtTime = (s) => parseLocal(s).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })
const fmtDay = (s) => parseLocal(s).toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })

function InterviewForm({ leads, onSubmit, onCancel }) {
  const today = ymd(new Date())
  const [f, setF] = useState({ lead_id: '', round: '', type: 'video', date: today, start: '10:00', end: '11:00', location: '', interviewers: '', notes: '' })
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [serverError, setServerError] = useState('')
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const validate = () => {
    const e = {}
    if (!f.lead_id) e.lead_id = 'Choose the application this interview is for'
    if (!f.date) e.date = 'Pick a date'
    if (!f.start) e.start = 'Pick a start time'
    if (f.end && f.start && f.end <= f.start) e.end = 'End must be after start'
    setErrors(e)
    return e
  }
  const submit = async (ev) => {
    ev.preventDefault()
    if (Object.keys(validate()).length) return
    setBusy(true); setServerError('')
    try {
      await onSubmit({
        lead_id: Number(f.lead_id), round: f.round, type: f.type,
        start_at: `${f.date}T${f.start}`, end_at: f.end ? `${f.date}T${f.end}` : undefined,
        location: f.location, interviewers: f.interviewers, notes: f.notes,
      })
    } catch (err) { setServerError(err.message || 'Could not save the interview') } finally { setBusy(false) }
  }
  if (!leads.length) {
    return <EmptyState icon={CalendarClock} title="No applications to attach this to"
      description="Interviews belong to an application. Add one to your pipeline first."
      action={{ label: 'Open pipeline', to: '/pipeline' }} />
  }
  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-3">
      {serverError && <p role="alert" className="text-sm text-danger bg-danger-bg rounded-md p-3">{serverError}</p>}
      <Select label="Application" value={f.lead_id} onChange={set('lead_id')} error={errors.lead_id}>
        <option value="">Choose…</option>
        {leads.map((l) => <option key={l.id} value={l.id}>{l.company} · {l.role}</option>)}
      </Select>
      <div className="grid grid-cols-2 gap-3">
        <Input label="Round" value={f.round} onChange={set('round')} placeholder="e.g. Hiring manager screen" />
        <Select label="Type" value={f.type} onChange={set('type')}>{TYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}</Select>
      </div>
      <div className="grid grid-cols-3 gap-3">
        <Input label="Date" type="date" value={f.date} onChange={set('date')} error={errors.date} />
        <Input label="Start" type="time" value={f.start} onChange={set('start')} error={errors.start} />
        <Input label="End" type="time" value={f.end} onChange={set('end')} error={errors.end} />
      </div>
      <Input label="Location or meeting link" value={f.location} onChange={set('location')} />
      <Input label="Interviewers" value={f.interviewers} onChange={set('interviewers')} help="Comma-separated names" />
      <Textarea label="Notes" rows={2} value={f.notes} onChange={set('notes')} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" loading={busy}>Add interview</Button>
      </div>
    </form>
  )
}

function Block({ iv, selected, onSelect }) {
  const s = parseLocal(iv.start_at)
  const e = iv.end_at ? parseLocal(iv.end_at) : new Date(s.getTime() + 3600e3)
  const startH = Math.max(DAY_START, s.getHours() + s.getMinutes() / 60)
  const endH = Math.min(DAY_END, Math.max(startH + 0.5, e.getHours() + e.getMinutes() / 60 + (e.getDate() !== s.getDate() ? 24 : 0)))
  return (
    <button
      type="button"
      onClick={() => onSelect(iv.id)}
      aria-pressed={selected}
      style={{ top: (startH - DAY_START) * HOUR_PX, height: Math.max(22, (endH - startH) * HOUR_PX - 2) }}
      className={`absolute left-1 right-1 rounded-md px-2 py-1 text-left overflow-hidden border ${FOCUS_RING} ${
        selected ? 'bg-accent-subtle border-accent' : 'bg-interview-bg border-transparent hover:border-interview'
      } ${iv.status === 'cancelled' ? 'opacity-60 line-through' : ''}`}
    >
      <span className="block text-xs font-medium text-text-primary truncate">{iv.company}</span>
      <span className="block text-[11px] text-text-secondary truncate tabular-nums">{fmtTime(iv.start_at)} · {iv.round || typeLabel(iv.type)}</span>
    </button>
  )
}

function WeekCalendar({ start, interviews, selectedId, onSelect }) {
  const days = Array.from({ length: 7 }, (_, i) => addDays(start, i))
  const hours = Array.from({ length: DAY_END - DAY_START }, (_, i) => DAY_START + i)
  const todayKey = ymd(new Date())
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[760px]">
        <div className="grid grid-cols-[56px_repeat(7,1fr)] border-b border-border-subtle">
          <div />
          {days.map((d) => {
            const isToday = ymd(d) === todayKey
            return (
              <div key={ymd(d)} className="px-2 py-2 text-center">
                <p className="text-xs text-text-secondary">{d.toLocaleDateString(undefined, { weekday: 'short' })}</p>
                <p className={`text-sm tabular-nums ${isToday ? 'font-semibold text-text-primary underline underline-offset-4' : 'text-text-primary'}`}
                  aria-current={isToday ? 'date' : undefined}>{d.getDate()}</p>
              </div>
            )
          })}
        </div>
        <div className="grid grid-cols-[56px_repeat(7,1fr)]">
          <div>
            {hours.map((h) => (
              <div key={h} style={{ height: HOUR_PX }} className="pr-2 text-right text-[11px] text-text-tertiary tabular-nums -translate-y-1.5">
                {new Date(2000, 0, 1, h).toLocaleTimeString(undefined, { hour: 'numeric' })}
              </div>
            ))}
          </div>
          {days.map((d) => {
            const key = ymd(d)
            const dayItems = interviews.filter((iv) => iv.start_at.slice(0, 10) === key)
            return (
              <div key={key} className="relative border-l border-border-subtle" style={{ height: hours.length * HOUR_PX }}
                aria-label={`${d.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' })}: ${dayItems.length} interviews`} role="group">
                {hours.map((h) => <div key={h} style={{ height: HOUR_PX }} className="border-t border-border-subtle" aria-hidden="true" />)}
                {dayItems.map((iv) => <Block key={iv.id} iv={iv} selected={iv.id === selectedId} onSelect={onSelect} />)}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

function ListView({ interviews, selectedId, onSelect }) {
  return (
    <ul className="divide-y divide-border-subtle">
      {interviews.map((iv) => {
        const sel = iv.id === selectedId
        return (
          <li key={iv.id}>
            <button type="button" onClick={() => onSelect(iv.id)} aria-pressed={sel}
              className={`w-full flex items-center gap-4 px-4 h-14 text-left ${FOCUS_RING} ${sel ? 'bg-accent-subtle shadow-[inset_2px_0_0_var(--accent)]' : 'hover:bg-surface-2'}`}>
              <span className="w-36 shrink-0 text-[13px] tabular-nums text-text-secondary">{fmtDay(iv.start_at)}, {fmtTime(iv.start_at)}</span>
              <span className="flex-1 min-w-0">
                <span className="block text-sm font-medium text-text-primary truncate">{iv.company} · {iv.role}</span>
                <span className="block text-xs text-text-secondary truncate">{iv.round || typeLabel(iv.type)}{iv.interviewers ? ` · ${iv.interviewers}` : ''}</span>
              </span>
              <Badge tone={STATUS_TONE[iv.status]}>{iv.status}</Badge>
            </button>
          </li>
        )
      })}
    </ul>
  )
}

function PrepKit({ iv, onChanged, onDeleted }) {
  const { toast } = useToast()
  const [generating, setGenerating] = useState(false)
  const [genError, setGenError] = useState(null)
  const [newItem, setNewItem] = useState('')
  const kit = iv.prep_kit

  const generate = async () => {
    setGenerating(true); setGenError(null)
    try { onChanged((await api.generateInterviewPrep(iv.id)).interview); toast({ type: 'success', title: 'Prep kit ready' }) }
    catch (e) { setGenError(e.code === 'ai_not_configured' ? 'No AI provider is set up. Add one in Settings › AI models.' : e.message) }
    finally { setGenerating(false) }
  }
  const saveItems = async (items) => {
    const prev = iv
    onChanged({ ...iv, prep_items: items }) // optimistic
    try { onChanged((await api.updateInterview(iv.id, { prep_items: items })).interview) }
    catch (e) { onChanged(prev); toast({ type: 'error', title: "Couldn't save checklist", description: e.message }) }
  }
  const setStatus = async (status) => {
    try { onChanged((await api.updateInterview(iv.id, { status })).interview); toast({ type: 'success', title: `Marked ${status}` }) }
    catch (e) { toast({ type: 'error', title: 'Update failed', description: e.message }) }
  }
  const remove = async () => {
    if (!window.confirm('Delete this interview?')) return
    try { await api.deleteInterview(iv.id); toast({ type: 'success', title: 'Interview deleted' }); onDeleted() }
    catch (e) { toast({ type: 'error', title: 'Delete failed', description: e.message }) }
  }

  const questions = (kit?.rounds || []).flatMap((r) => r.likely_questions || []).slice(0, 10)
  const stories = kit?.star_stories || []
  const H = ({ children }) => <h4 className="text-[13px] font-semibold text-text-primary mb-1.5">{children}</h4>

  return (
    <div className="flex flex-col">
      <div className="px-5 py-4 border-b border-border-subtle">
        <p className="text-xs text-text-secondary tabular-nums">{fmtDay(iv.start_at)}, {fmtTime(iv.start_at)}{iv.end_at ? `–${fmtTime(iv.end_at)}` : ''}</p>
        <h3 className="text-[15px] font-semibold text-text-primary mt-0.5">
          <Link to={`/pipeline/${iv.lead_id}`} className={`hover:underline rounded-sm ${FOCUS_RING}`}>{iv.company}</Link>
        </h3>
        <p className="text-[13px] text-text-secondary">{iv.role} · {iv.round || typeLabel(iv.type)}</p>
        <div className="mt-2 flex flex-col gap-1 text-[13px] text-text-secondary">
          {iv.location && <span className="flex items-center gap-1.5 break-all"><MapPin size={12} aria-hidden="true" />
            {/^https?:\/\//.test(iv.location) ? <a href={iv.location} target="_blank" rel="noreferrer" className={`underline rounded-sm ${FOCUS_RING}`}>{iv.location}</a> : iv.location}</span>}
          {iv.interviewers && <span className="flex items-center gap-1.5"><Users size={12} aria-hidden="true" />{iv.interviewers}</span>}
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          <Badge tone={STATUS_TONE[iv.status]}>{iv.status}</Badge>
          {iv.status !== 'completed' && <Button size="sm" variant="ghost" onClick={() => setStatus('completed')}>Mark done</Button>}
          {iv.status === 'scheduled' && <Button size="sm" variant="ghost" onClick={() => setStatus('cancelled')}>Cancel</Button>}
          <Button size="sm" variant="ghost" icon={Download} onClick={() => api.downloadInterviewsIcs({ id: iv.id }).catch((e) => toast({ type: 'error', title: e.message }))}>.ics</Button>
          <Button size="sm" variant="destructive" icon={Trash2} aria-label="Delete interview" onClick={remove} />
        </div>
      </div>

      <div className="px-5 py-4 border-b border-border-subtle">
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-[15px] font-semibold text-text-primary">Prep kit</h3>
          <Button size="sm" icon={kit ? RefreshCw : Sparkles} loading={generating} onClick={generate}>{kit ? 'Regenerate' : 'Generate'}</Button>
        </div>
        {generating && <p className="text-xs text-text-secondary" aria-live="polite">Reading your profile… drafting questions and STAR stories…</p>}
        {genError && <p role="alert" className="text-[13px] text-danger bg-danger-bg rounded-md p-3 mt-2">{genError}</p>}
        {!kit && !generating && !genError && (
          <p className="text-[13px] text-text-secondary">Generate a company brief, likely questions and STAR stories drawn from your profile.</p>
        )}
        {kit && (
          <div className="flex flex-col gap-4 mt-2">
            {kit.process_overview && <div><H>Company brief</H><p className="text-[13px] text-text-secondary whitespace-pre-wrap">{kit.process_overview}</p></div>}
            {questions.length > 0 && <div><H>Likely questions</H>
              <ol className="list-decimal pl-5 text-[13px] text-text-secondary space-y-1">{questions.map((q, i) => <li key={i}>{q}</li>)}</ol></div>}
            {stories.length > 0 && <div><H>STAR stories from your profile</H>
              <ul className="divide-y divide-border-subtle">{stories.map((s, i) => (
                <li key={i} className="py-2 text-[13px]">
                  <p className="font-medium text-text-primary">{s.title}</p>
                  <p className="text-text-secondary"><b className="font-medium">S</b> {s.situation} <b className="font-medium">T</b> {s.task} <b className="font-medium">A</b> {s.action} <b className="font-medium">R</b> {s.result}</p>
                </li>))}</ul>
              <p className="text-xs text-text-tertiary mt-1">AI-generated from your profile. Check every detail before you use it.</p></div>}
          </div>
        )}
      </div>

      <div className="px-5 py-4">
        <h3 className="text-[15px] font-semibold text-text-primary mb-2">Checklist</h3>
        {iv.prep_items.length === 0 && <p className="text-[13px] text-text-secondary mb-2">No prep items yet.</p>}
        <ul className="flex flex-col gap-1.5">
          {iv.prep_items.map((it, i) => (
            <li key={i} className="flex items-start gap-2">
              <input type="checkbox" id={`prep-${iv.id}-${i}`} checked={it.done} className="mt-0.5 w-4 h-4 accent-[var(--accent)]"
                onChange={() => saveItems(iv.prep_items.map((x, j) => (j === i ? { ...x, done: !x.done } : x)))} />
              <label htmlFor={`prep-${iv.id}-${i}`} className={`text-[13px] ${it.done ? 'line-through text-text-tertiary' : 'text-text-primary'}`}>{it.text}</label>
            </li>
          ))}
        </ul>
        <form className="flex gap-2 mt-3 items-end" onSubmit={(e) => { e.preventDefault(); if (newItem.trim()) { saveItems([...iv.prep_items, { text: newItem.trim(), done: false }]); setNewItem('') } }}>
          <Input label="Add item" value={newItem} onChange={(e) => setNewItem(e.target.value)} wrapperClassName="flex-1" />
          <Button type="submit" disabled={!newItem.trim()}>Add</Button>
        </form>
      </div>
    </div>
  )
}

export default function Interviews() {
  const { toast } = useToast()
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'list' ? 'list' : 'week'
  const selectedId = params.get('id') ? Number(params.get('id')) : null
  const week = weekStart(params.get('week') ? parseLocal(params.get('week')) : new Date())
  const weekKey = ymd(week)
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [leads, setLeads] = useState([])
  const [adding, setAdding] = useState(false)
  const [selected, setSelected] = useState(null)

  const setParam = (updates) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(updates)) { if (v == null) next.delete(k); else next.set(k, String(v)) }
    setParams(next, { replace: true })
  }

  const load = useCallback(async () => {
    setError(null)
    try {
      const q = view === 'week' ? { start: weekKey, end: ymd(addDays(parseLocal(weekKey), 7)) } : {}
      setItems((await api.getInterviews(q)).interviews || [])
    } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [view, weekKey])
  useEffect(() => { setLoading(true); load() }, [load])
  useEffect(() => { api.getPipeline().then((r) => setLeads(r.leads || [])).catch(() => {}) }, [])

  useEffect(() => {
    if (!selectedId) { setSelected(null); return }
    const found = items.find((i) => i.id === selectedId)
    if (found) { setSelected(found); return }
    api.getInterviews({}).then((r) => setSelected((r.interviews || []).find((i) => i.id === selectedId) || null)).catch(() => setSelected(null))
  }, [selectedId, items])

  const onChanged = (iv) => { setSelected(iv); setItems((xs) => xs.map((x) => (x.id === iv.id ? iv : x))) }
  const listItems = view === 'list'
    ? [...items].sort((a, b) => {
        const now = ymd(new Date())
        const ua = a.start_at >= now, ub = b.start_at >= now
        return ua !== ub ? (ua ? -1 : 1) : ua ? a.start_at.localeCompare(b.start_at) : b.start_at.localeCompare(a.start_at)
      })
    : items

  const weekLabel = `${week.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} – ${addDays(week, 6).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })}`

  return (
    <div className="pb-10">
      <PageHeader title="Interviews" purpose="Your schedule, with a prep kit for each conversation."
        actions={<>
          <Button icon={Download} onClick={() => api.downloadInterviewsIcs(view === 'week' ? { start: weekKey, end: ymd(addDays(week, 7)) } : {}).catch((e) => toast({ type: 'error', title: e.message }))}>
            Export .ics
          </Button>
          <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>Add interview</Button>
        </>} />

      <div className="px-8 mt-6 flex items-center gap-3">
        <div role="group" aria-label="View" className="flex gap-1">
          <Button size="sm" variant={view === 'week' ? 'secondary' : 'ghost'} icon={CalendarDays} aria-pressed={view === 'week'} onClick={() => setParam({ view: null })}>Week</Button>
          <Button size="sm" variant={view === 'list' ? 'secondary' : 'ghost'} icon={List} aria-pressed={view === 'list'} onClick={() => setParam({ view: 'list' })}>List</Button>
        </div>
        {view === 'week' && (
          <div className="flex items-center gap-1 ml-2">
            <Button size="sm" variant="ghost" icon={ChevronLeft} aria-label="Previous week" onClick={() => setParam({ week: ymd(addDays(week, -7)) })} />
            <Button size="sm" variant="ghost" onClick={() => setParam({ week: null })}>This week</Button>
            <Button size="sm" variant="ghost" icon={ChevronRight} aria-label="Next week" onClick={() => setParam({ week: ymd(addDays(week, 7)) })} />
            <span className="ml-2 text-sm font-medium text-text-primary tabular-nums" aria-live="polite">{weekLabel}</span>
          </div>
        )}
      </div>

      <div className="px-8 mt-4 flex gap-4 items-start">
        <div className="flex-1 min-w-0 bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] overflow-hidden" aria-busy={loading}>
          {loading ? <div className="p-4"><Skeleton rows={6} height={44} label="Loading interviews" /></div>
            : error ? <ErrorState title="Couldn't load interviews" description={error} onRetry={() => { setLoading(true); load() }} />
            : view === 'week'
              ? <>
                  <WeekCalendar start={week} interviews={items} selectedId={selectedId} onSelect={(id) => setParam({ id })} />
                  {items.length === 0 && <p className="text-[13px] text-text-secondary text-center py-3 border-t border-border-subtle">No interviews this week.</p>}
                </>
              : listItems.length === 0
                ? <EmptyState icon={CalendarClock} title="No interviews yet" description="Add an interview to an application to get a prep kit and calendar file."
                    action={{ label: 'Add interview', onClick: () => setAdding(true) }} />
                : <ListView interviews={listItems} selectedId={selectedId} onSelect={(id) => setParam({ id })} />}
        </div>

        <aside aria-label="Prep kit" className="w-[380px] shrink-0 bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] max-h-[calc(100vh-180px)] overflow-y-auto">
          {selected
            ? <PrepKit key={selected.id} iv={selected} onChanged={onChanged} onDeleted={() => { setParam({ id: null }); load() }} />
            : <EmptyState icon={Sparkles} title="Select an interview" description="Pick an interview to see its prep kit and checklist." />}
        </aside>
      </div>

      <Modal open={adding} title="Add interview" onClose={() => setAdding(false)}>
        <InterviewForm leads={leads} onCancel={() => setAdding(false)}
          onSubmit={async (d) => {
            const r = await api.createInterview(d)
            toast({ type: 'success', title: 'Interview added' })
            setAdding(false)
            setParam({ id: r.interview.id, ...(view === 'week' ? { week: r.interview.start_at.slice(0, 10) } : {}) })
            await load()
          }} />
      </Modal>
    </div>
  )
}
