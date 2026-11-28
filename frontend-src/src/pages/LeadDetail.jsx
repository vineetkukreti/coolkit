import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Check, Send, XCircle, Plus, CalendarClock, FileText, Users, Mail } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import PageTabs from '../components/PageTabs'
import { Button, Input, Textarea, Select, Skeleton, ErrorState, EmptyState, Badge, StageDot } from '../components/ui'
import { FOCUS_RING } from '../components/ui/Button'
import { ActivityList, AddTaskForm, TaskRow, relationshipLabel, fmtDate, fmtDateTime } from '../components/crm'

const STEPS = [
  { key: 'saved', label: 'Saved' }, { key: 'applied', label: 'Applied' }, { key: 'screening', label: 'Screening' },
  { key: 'interview', label: 'Interview' }, { key: 'offer', label: 'Offer' },
]
const TABS = [
  { key: 'activity', label: 'Activity' }, { key: 'tasks', label: 'Tasks' }, { key: 'interviews', label: 'Interviews' },
  { key: 'documents', label: 'Documents' }, { key: 'notes', label: 'Notes' },
]

function Stepper({ current, onMove, busy }) {
  const idx = STEPS.findIndex((s) => s.key === current)
  return (
    <ol className="flex items-center gap-1" aria-label="Application stage">
      {STEPS.map((s, i) => {
        const active = s.key === current
        const done = idx >= 0 && i < idx
        return (
          <li key={s.key} className="flex items-center gap-1">
            {i > 0 && <span aria-hidden="true" className={`w-6 h-px ${done || active ? 'bg-text-secondary' : 'bg-border'}`} />}
            <button type="button" disabled={busy} onClick={() => !active && onMove(s.key)} aria-current={active ? 'step' : undefined}
              className={`inline-flex items-center gap-1.5 h-7 px-2.5 rounded-md text-xs font-medium ${FOCUS_RING} disabled:opacity-40 ${
                active ? 'bg-accent-subtle text-text-primary shadow-[inset_0_0_0_1px_var(--accent)]' : 'bg-surface-2 text-text-secondary hover:text-text-primary'}`}>
              {done ? <Check size={12} aria-hidden="true" /> : <StageDot stage={s.key} />}
              {s.label}
            </button>
          </li>
        )
      })}
      {current === 'closed' && <li className="ml-2"><Badge>Closed</Badge></li>}
    </ol>
  )
}

function Composer({ leadId, onDone }) {
  const { toast } = useToast()
  const [mode, setMode] = useState('note')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    if (!text.trim()) return
    setBusy(true)
    try { await api.addLeadEntry(leadId, mode, text.trim()); setText(''); toast({ type: 'success', title: mode === 'call' ? 'Call logged' : 'Note added' }); onDone() }
    catch (err) { toast({ type: 'error', title: 'Could not save', description: err.message }) } finally { setBusy(false) }
  }
  return (
    <div className="px-5 py-4 border-b border-border-subtle">
      <div role="group" aria-label="Composer mode" className="flex gap-1 mb-3">
        {[['note', 'Note'], ['call', 'Log call'], ['task', 'Add task']].map(([k, l]) => (
          <Button key={k} size="sm" variant={mode === k ? 'secondary' : 'ghost'} aria-pressed={mode === k} onClick={() => setMode(k)}>{l}</Button>
        ))}
      </div>
      {mode === 'task'
        ? <AddTaskForm autoFocus={false} onSubmit={async (d) => { await api.createTask({ ...d, lead_id: leadId }); toast({ type: 'success', title: 'Task added' }); onDone() }} />
        : (
          <form onSubmit={submit} className="flex flex-col gap-2">
            <Textarea id="note-input" label={mode === 'call' ? 'Call summary' : 'Note'} rows={3} value={text} onChange={(e) => setText(e.target.value)} />
            <div className="flex justify-end"><Button type="submit" loading={busy} disabled={!text.trim()}>{mode === 'call' ? 'Log call' : 'Add note'}</Button></div>
          </form>
        )}
    </div>
  )
}

function DetailsPanel({ crm, onSave }) {
  const [edit, setEdit] = useState(false)
  const [f, setF] = useState({})
  const [busy, setBusy] = useState(false)
  const lead = crm.lead
  const start = () => { setF({ resume_version: lead.resume_version || '', salary_expectation: lead.salary_expectation || '', applied_at: (lead.applied_at || '').slice(0, 10) }); setEdit(true) }
  const save = async (e) => { e.preventDefault(); setBusy(true); try { await onSave(f); setEdit(false) } finally { setBusy(false) } }
  return (
    <section className="px-5 py-4">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-[15px] font-semibold text-text-primary">Details</h3>
        {!edit && <Button size="sm" variant="ghost" onClick={start}>Edit</Button>}
      </div>
      {edit ? (
        <form onSubmit={save} className="flex flex-col gap-3">
          <Input label="Resume version used" value={f.resume_version} onChange={(e) => setF({ ...f, resume_version: e.target.value })} />
          <Input label="Salary expectation" value={f.salary_expectation} onChange={(e) => setF({ ...f, salary_expectation: e.target.value })} />
          <Input label="Applied date" type="date" value={f.applied_at} onChange={(e) => setF({ ...f, applied_at: e.target.value })} />
          <div className="flex justify-end gap-2"><Button variant="ghost" onClick={() => setEdit(false)}>Cancel</Button><Button type="submit" loading={busy}>Save</Button></div>
        </form>
      ) : (
        <dl className="grid grid-cols-[120px_1fr] gap-y-1.5 text-[13px]">
          <dt className="text-text-secondary">Source</dt><dd className="text-text-primary">{lead.source === 'email' ? 'LinkedIn post' : lead.source || '—'}</dd>
          <dt className="text-text-secondary">Resume version</dt><dd className="text-text-primary">{lead.resume_version || '—'}</dd>
          <dt className="text-text-secondary">Salary expectation</dt><dd className="text-text-primary">{lead.salary_expectation || '—'}</dd>
          <dt className="text-text-secondary">Applied</dt><dd className="text-text-primary tabular-nums">{lead.applied_at ? fmtDate(lead.applied_at, { year: true }) : '—'}</dd>
        </dl>
      )}
    </section>
  )
}

export default function LeadDetail() {
  const { id } = useParams()
  const leadId = Number(id)
  const navigate = useNavigate()
  const { toast } = useToast()
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || 'activity'
  const [lead, setLead] = useState(null)
  const [crm, setCrm] = useState(null)
  const [error, setError] = useState(null)
  const [moving, setMoving] = useState(false)
  const [contactPick, setContactPick] = useState('')
  const [allContacts, setAllContacts] = useState([])

  const load = useCallback(async () => {
    setError(null)
    try {
      const [l, c] = await Promise.all([api.getPipelineLead(leadId), api.getLeadCrm(leadId)])
      setLead(l); setCrm(c)
    } catch (e) { setError(e) }
  }, [leadId])
  useEffect(() => { load() }, [load])
  useEffect(() => { api.getContacts().then((r) => setAllContacts(r.contacts || [])).catch(() => {}) }, [])

  const move = async (stage) => {
    const prev = crm
    setCrm({ ...crm, lead: { ...crm.lead, crm_stage: stage } }) // optimistic
    setMoving(true)
    try { await api.moveLeadStage(leadId, stage); toast({ type: 'success', title: `Moved to ${stage[0].toUpperCase()}${stage.slice(1)}` }); await load() }
    catch (e) { setCrm(prev); toast({ type: 'error', title: 'Stage change failed', description: e.message }) } finally { setMoving(false) }
  }
  const toggleTask = async (t) => {
    try { await api.updateTask(t.id, { done: !t.done }); await load() } catch (e) { toast({ type: 'error', title: 'Update failed', description: e.message }) }
  }
  const deleteTask = async (t) => {
    try { await api.deleteTask(t.id); await load() } catch (e) { toast({ type: 'error', title: 'Delete failed', description: e.message }) }
  }
  const linkContact = async () => {
    if (!contactPick) return
    try { await api.linkContact(Number(contactPick), leadId); setContactPick(''); await load() } catch (e) { toast({ type: 'error', title: 'Link failed', description: e.message }) }
  }

  if (error) {
    return error.status === 404
      ? <EmptyState title="Application not found" description="It may have been removed." action={{ label: 'Back to pipeline', to: '/pipeline' }} />
      : <ErrorState title="Couldn't load this application" description={error.message} onRetry={load} />
  }
  if (!lead || !crm) return <div className="p-8"><Skeleton rows={8} height={44} label="Loading application" /></div>

  // Merge new CRM activity with legacy pipeline events (emails, replies) not mirrored there.
  const legacy = (lead.events || [])
    .filter((e) => e.event_type !== 'stage_change' && e.event_type !== 'note')
    .map((e) => ({ key: `ev-${e.id}`, type: e.event_type, event_type: e.event_type, title: e.title || e.event_type, detail: e.content, created_at: e.created_at }))
  const legacyStageNotes = (lead.events || []).filter((e) => (e.event_type === 'stage_change' || e.event_type === 'note')
    && !crm.activities.some((a) => a.type === e.event_type && Math.abs(new Date(a.created_at.replace(' ', 'T') + 'Z') - new Date(e.created_at.replace(' ', 'T') + 'Z')) < 5000))
    .map((e) => ({ key: `ev-${e.id}`, type: e.event_type, title: e.title, detail: e.content, created_at: e.created_at }))
  const timeline = [...crm.activities.map((a) => ({ ...a, key: `a-${a.id}` })), ...legacy, ...legacyStageNotes]
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))
  const openTasks = crm.tasks.filter((t) => !t.done)
  const linkable = allContacts.filter((c) => !crm.contacts.some((x) => x.id === c.id))

  return (
    <div className="pb-10">
      <header className="px-8 pt-8">
        <Link to="/pipeline" className={`inline-flex items-center gap-1 text-[13px] text-text-secondary hover:text-text-primary rounded-sm ${FOCUS_RING}`}>
          <ArrowLeft size={14} aria-hidden="true" /> Pipeline
        </Link>
        <div className="flex items-start justify-between gap-4 mt-2">
          <div className="min-w-0">
            <h1 className="text-2xl leading-8 font-semibold tracking-[-0.015em] text-text-primary">{lead.role || 'Application'}</h1>
            <p className="text-sm text-text-secondary">{lead.company}{lead.location ? ` · ${lead.location}` : ''}</p>
          </div>
          <div className="flex gap-2 shrink-0">
            <Button variant="secondary" icon={FileText} onClick={() => navigate(`/studio/${lead.id}`)}>Open in Apply Studio</Button>
            <Button icon={Send} onClick={() => navigate(`/outreach?lead=${lead.id}`)}>Send follow-up</Button>
            <Button variant="destructive" icon={XCircle} onClick={() => move('closed')} disabled={crm.lead.crm_stage === 'closed'}>Mark rejected</Button>
          </div>
        </div>
        <div className="mt-4"><Stepper current={crm.lead.crm_stage} onMove={move} busy={moving} /></div>
      </header>

      <div className="px-8 mt-6 flex gap-4 items-start">
        <div className="flex-1 min-w-0 bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] overflow-hidden">
          <div className="px-5"><PageTabs tabs={TABS.map((t) => ({ ...t, label: t.key === 'tasks' ? `Tasks ${openTasks.length || ''}`.trim() : t.label }))}
            activeTab={tab} onTabChange={(k) => setParams({ tab: k }, { replace: true })} /></div>
          <Composer leadId={leadId} onDone={load} />
          <div role="tabpanel" className="px-5 py-2">
            {tab === 'activity' && <ActivityList items={timeline} empty="No activity yet. Add a note or log a call above." />}
            {tab === 'tasks' && (crm.tasks.length
              ? <ul className="divide-y divide-border-subtle">{crm.tasks.map((t) => <TaskRow key={t.id} task={t} onToggle={toggleTask} onDelete={deleteTask} />)}</ul>
              : <p className="text-sm text-text-secondary py-6 text-center">No tasks. Use “Add task” above.</p>)}
            {tab === 'interviews' && (crm.interviews.length
              ? <ul className="divide-y divide-border-subtle">{crm.interviews.map((iv) => (
                  <li key={iv.id} className="flex items-center gap-3 py-3">
                    <CalendarClock size={14} aria-hidden="true" className="text-text-secondary" />
                    <Link to={`/interviews?view=list&id=${iv.id}`} className={`flex-1 text-sm text-text-primary hover:underline rounded-sm ${FOCUS_RING}`}>
                      {iv.round || iv.type} <span className="text-text-secondary tabular-nums">· {fmtDateTime(iv.start_at)}</span>
                    </Link>
                    <Badge tone={iv.status === 'completed' ? 'success' : iv.status === 'cancelled' ? 'neutral' : 'interview'}>{iv.status}</Badge>
                  </li>))}</ul>
              : <EmptyState icon={CalendarClock} title="No interviews scheduled" description="Add one from the Interviews page." action={{ label: 'Open interviews', to: '/interviews' }} />)}
            {tab === 'documents' && (
              <div className="py-4 text-[13px]">
                {(lead.emails || []).length > 0 && <>
                  <h3 className="text-[13px] font-semibold text-text-primary mb-1">Emails</h3>
                  <ul className="divide-y divide-border-subtle mb-4">{lead.emails.map((e) => (
                    <li key={e.id} className="flex items-center gap-2 py-2"><Mail size={14} aria-hidden="true" className="text-text-secondary" />
                      <span className="flex-1 text-text-primary truncate">{e.subject || '(no subject)'}</span>
                      <span className="text-text-tertiary">{e.status}</span></li>))}</ul></>}
                <EmptyState icon={FileText} title={crm.lead.resume_version ? `Resume: ${crm.lead.resume_version}` : 'No documents attached'}
                  description="Document storage isn't built yet. Record the resume version in Details." action={{ label: 'Open documents', to: '/resume-builder' }} />
              </div>
            )}
            {tab === 'notes' && ((lead.notes || []).length
              ? <ul className="divide-y divide-border-subtle">{lead.notes.map((n) => (
                  <li key={n.id} className="py-3"><p className="text-xs text-text-tertiary tabular-nums">{fmtDateTime(n.created_at, { utc: true })}</p>
                    <p className="text-sm text-text-primary whitespace-pre-wrap">{n.content}</p></li>))}</ul>
              : <p className="text-sm text-text-secondary py-6 text-center">No notes yet.</p>)}
          </div>
        </div>

        <aside className="w-80 shrink-0 bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] divide-y divide-border-subtle">
          <section className="px-5 py-4">
            <h3 className="text-[15px] font-semibold text-text-primary mb-2">People</h3>
            {crm.contacts.length === 0 ? <p className="text-[13px] text-text-secondary">No one linked yet.</p> : (
              <ul className="flex flex-col gap-2">{crm.contacts.map((c) => (
                <li key={c.id}><Link to={`/contacts?id=${c.id}`} className={`block rounded-sm hover:underline ${FOCUS_RING}`}>
                  <span className="block text-sm font-medium text-text-primary">{c.name}</span>
                  <span className="block text-xs text-text-secondary">{relationshipLabel(c.relationship)}{c.email ? ` · ${c.email}` : ''}</span>
                </Link></li>))}</ul>
            )}
            {linkable.length > 0 && (
              <div className="flex gap-2 items-end mt-3">
                <Select label="Add person" value={contactPick} onChange={(e) => setContactPick(e.target.value)} wrapperClassName="flex-1">
                  <option value="">Choose…</option>
                  {linkable.map((c) => <option key={c.id} value={c.id}>{c.name}{c.company ? ` · ${c.company}` : ''}</option>)}
                </Select>
                <Button icon={Plus} aria-label="Link person" disabled={!contactPick} onClick={linkContact} />
              </div>
            )}
            {allContacts.length === 0 && <Link to="/contacts" className={`inline-flex items-center gap-1 mt-2 text-[13px] text-text-primary underline rounded-sm ${FOCUS_RING}`}><Users size={12} aria-hidden="true" />Add contacts</Link>}
          </section>
          <section className="px-5 py-4">
            <h3 className="text-[15px] font-semibold text-text-primary mb-1">Next tasks</h3>
            {openTasks.length === 0 ? <p className="text-[13px] text-text-secondary">Nothing due.</p>
              : <ul className="divide-y divide-border-subtle">{openTasks.slice(0, 5).map((t) => <TaskRow key={t.id} task={t} onToggle={toggleTask} />)}</ul>}
          </section>
          <DetailsPanel crm={crm} onSave={async (d) => {
            try { await api.updateLeadDetails(leadId, d); toast({ type: 'success', title: 'Details saved' }); await load() }
            catch (e) { toast({ type: 'error', title: 'Save failed', description: e.message }); throw e }
          }} />
        </aside>
      </div>
    </div>
  )
}
