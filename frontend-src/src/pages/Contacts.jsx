import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Users, Plus, Search, Download, Mail, Phone, CheckSquare, ExternalLink, Sparkles, Copy, Trash2, Link2, X } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import { Button, Input, Textarea, Select, PageHeader, Skeleton, EmptyState, ErrorState, StageBadge } from '../components/ui'
import { FOCUS_RING } from '../components/ui/Button'
import {
  Chip, Drawer, Modal, ActivityList, AddTaskForm, TaskRow, RELATIONSHIPS, relationshipLabel, fmtDate,
} from '../components/crm'

const SEGMENTS = [
  { key: 'all', label: 'All' },
  { key: 'recruiters', label: 'Recruiters' },
  { key: 'hiring_managers', label: 'Hiring managers' },
  { key: 'referrals', label: 'Referrals' },
  { key: 'follow_up', label: 'Need follow-up' },
]

const EMPTY_FORM = { name: '', title: '', company: '', email: '', linkedin: '', relationship: 'recruiter', notes: '', lead_id: '' }

function ContactForm({ initial = EMPTY_FORM, leads, onSubmit, onCancel, submitLabel }) {
  const [form, setForm] = useState(() => {
    const f = { ...EMPTY_FORM }
    for (const k of Object.keys(EMPTY_FORM)) if (initial[k] != null) f[k] = String(initial[k])
    return f
  })
  const [errors, setErrors] = useState({})
  const [busy, setBusy] = useState(false)
  const [serverError, setServerError] = useState('')
  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: undefined })) }
  const validate = (k = null) => {
    const errs = {}
    if (!form.name.trim()) errs.name = 'Name is required'
    if (form.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email.trim())) errs.email = 'Enter a valid email address'
    if (form.linkedin && !/^https?:\/\//.test(form.linkedin.trim())) errs.linkedin = 'Use a full URL starting with https://'
    setErrors((x) => (k ? { ...x, [k]: errs[k] } : errs))
    return errs
  }
  const submit = async (e) => {
    e.preventDefault()
    if (Object.keys(validate()).length) return
    setBusy(true); setServerError('')
    try {
      const data = { ...form }
      data.lead_id = data.lead_id ? Number(data.lead_id) : undefined
      await onSubmit(data)
    } catch (err) {
      setServerError(err.message || 'Could not save the contact')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={submit} noValidate className="flex flex-col gap-4">
      {serverError && <p role="alert" className="text-sm text-danger bg-danger-bg rounded-md p-3">{serverError}</p>}
      <div className="grid grid-cols-2 gap-3">
        <Input label="Name" value={form.name} onChange={set('name')} onBlur={() => validate('name')} error={errors.name} required />
        <Select label="Relationship" value={form.relationship} onChange={set('relationship')}>
          {RELATIONSHIPS.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
        </Select>
        <Input label="Title" value={form.title} onChange={set('title')} placeholder="e.g. Talent partner" />
        <Input label="Company" value={form.company} onChange={set('company')} />
        <Input label="Email" type="email" value={form.email} onChange={set('email')} onBlur={() => validate('email')} error={errors.email} />
        <Input label="LinkedIn" value={form.linkedin} onChange={set('linkedin')} onBlur={() => validate('linkedin')} error={errors.linkedin} placeholder="https://linkedin.com/in/…" />
      </div>
      {leads && (
        <Select label="Linked application (optional)" value={form.lead_id} onChange={set('lead_id')}>
          <option value="">None</option>
          {leads.map((l) => <option key={l.id} value={l.id}>{l.company} · {l.role}</option>)}
        </Select>
      )}
      <Textarea label="Notes" rows={3} value={form.notes} onChange={set('notes')} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" loading={busy}>{submitLabel}</Button>
      </div>
    </form>
  )
}

function InteractionForm({ onSubmit, onCancel }) {
  const [kind, setKind] = useState('email')
  const [notes, setNotes] = useState('')
  const [at, setAt] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true); setError('')
    try { await onSubmit({ kind, notes, at: at || undefined }) } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      {error && <p role="alert" className="text-sm text-danger bg-danger-bg rounded-md p-3">{error}</p>}
      <div className="grid grid-cols-2 gap-3">
        <Select label="Type" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="email">Email</option><option value="call">Call</option><option value="meeting">Meeting</option>
          <option value="message">Message</option><option value="other">Other</option>
        </Select>
        <Input label="When (optional)" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} help="Defaults to now" />
      </div>
      <Textarea label="Notes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onCancel}>Cancel</Button>
        <Button type="submit" loading={busy}>Log interaction</Button>
      </div>
    </form>
  )
}

function Section({ title, action, children }) {
  return (
    <section className="px-5 py-4 border-b border-border-subtle">
      <div className="flex items-center justify-between mb-2">
        <h3 className="text-[15px] font-semibold text-text-primary">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  )
}

function ContactDrawer({ contactId, leads, onClose, onChanged }) {
  const { toast } = useToast()
  const [c, setC] = useState(null)
  const [error, setError] = useState(null)
  const [mode, setMode] = useState(null) // 'edit' | 'interaction' | 'task'
  const [draft, setDraft] = useState(null)
  const [drafting, setDrafting] = useState(false)
  const [linkLead, setLinkLead] = useState('')

  const load = useCallback(async () => {
    setError(null)
    try { setC((await api.getContact(contactId)).contact) } catch (e) { setError(e.message) }
  }, [contactId])
  useEffect(() => { setC(null); setDraft(null); setMode(null); load() }, [load])

  const refresh = async () => { await load(); onChanged() }

  const draftEmail = async () => {
    const lead = c.leads?.[0]
    if (!c.company && !lead?.company) { toast({ type: 'error', title: 'Add a company first', description: 'Drafting needs the company name.' }); return }
    setDrafting(true)
    try {
      const res = await api.generateOutreach({ company: c.company || lead.company, role: lead?.role || '', recruiter_name: c.name })
      if (res.error) throw new Error(res.error)
      setDraft(res.cold_email || null)
      if (!res.cold_email) toast({ type: 'error', title: 'No draft returned', description: 'Try again in a moment.' })
    } catch (e) {
      toast({ type: 'error', title: "Couldn't draft the email", description: e.code === 'ai_not_configured' ? 'Set up an AI provider in Settings › AI models.' : e.message })
    } finally { setDrafting(false) }
  }

  const toggleTask = async (t) => {
    try { await api.updateTask(t.id, { done: !t.done }); await refresh() } catch (e) { toast({ type: 'error', title: 'Update failed', description: e.message }) }
  }

  const remove = async () => {
    if (!window.confirm(`Delete ${c.name}? Their activity history stays on linked applications.`)) return
    try { await api.deleteContact(c.id); toast({ type: 'success', title: 'Contact deleted' }); onChanged(); onClose() } catch (e) { toast({ type: 'error', title: 'Delete failed', description: e.message }) }
  }

  const doLink = async () => {
    if (!linkLead) return
    try { await api.linkContact(c.id, Number(linkLead)); setLinkLead(''); await refresh() } catch (e) { toast({ type: 'error', title: 'Link failed', description: e.message }) }
  }
  const doUnlink = async (leadId) => {
    try { await api.unlinkContact(c.id, leadId); await refresh() } catch (e) { toast({ type: 'error', title: 'Unlink failed', description: e.message }) }
  }

  return (
    <Drawer open title={c?.name || 'Contact'} onClose={onClose}>
      {error ? <ErrorState title="Couldn't load this contact" description={error} onRetry={load} />
        : !c ? <div className="p-5"><Skeleton rows={6} height={28} label="Loading contact" /></div>
        : mode === 'edit' ? (
          <div className="p-5">
            <ContactForm initial={{ ...c, lead_id: '' }} submitLabel="Save changes" onCancel={() => setMode(null)}
              onSubmit={async (data) => { delete data.lead_id; await api.updateContact(c.id, data); toast({ type: 'success', title: 'Contact saved' }); setMode(null); await refresh() }} />
          </div>
        ) : (
          <>
            <Section title="Details" action={<Button size="sm" variant="ghost" onClick={() => setMode('edit')}>Edit</Button>}>
              <dl className="grid grid-cols-[110px_1fr] gap-y-1.5 text-[13px]">
                <dt className="text-text-secondary">Role</dt><dd className="text-text-primary">{c.title || '—'}</dd>
                <dt className="text-text-secondary">Company</dt><dd className="text-text-primary">{c.company || '—'}</dd>
                <dt className="text-text-secondary">Relationship</dt><dd className="text-text-primary">{relationshipLabel(c.relationship)}</dd>
                <dt className="text-text-secondary">Email</dt>
                <dd className="text-text-primary break-all">{c.email ? <a className={`underline underline-offset-2 rounded-sm ${FOCUS_RING}`} href={`mailto:${c.email}`}>{c.email}</a> : '—'}</dd>
                <dt className="text-text-secondary">LinkedIn</dt>
                <dd className="text-text-primary">{c.linkedin ? <a className={`inline-flex items-center gap-1 underline underline-offset-2 rounded-sm ${FOCUS_RING}`} href={c.linkedin} target="_blank" rel="noreferrer"><ExternalLink size={12} aria-hidden="true" />Profile</a> : '—'}</dd>
                <dt className="text-text-secondary">Last contacted</dt><dd className="text-text-primary tabular-nums">{fmtDate(c.last_contacted, { year: true })}</dd>
              </dl>
              {c.notes && <p className="text-[13px] text-text-secondary mt-3 whitespace-pre-wrap">{c.notes}</p>}
            </Section>

            <Section title="Actions">
              <div className="flex flex-wrap gap-2">
                <Button size="sm" icon={Sparkles} loading={drafting} onClick={draftEmail}>Draft email</Button>
                <Button size="sm" icon={Phone} onClick={() => setMode('interaction')}>Log interaction</Button>
                <Button size="sm" icon={CheckSquare} onClick={() => setMode('task')}>Add task</Button>
                <Button size="sm" variant="destructive" icon={Trash2} onClick={remove}>Delete</Button>
              </div>
              {drafting && <p className="text-xs text-text-secondary mt-2" aria-live="polite">Drafting with your profile and the company context…</p>}
              {mode === 'interaction' && (
                <div className="mt-4"><InteractionForm onCancel={() => setMode(null)}
                  onSubmit={async (d) => { await api.logContactInteraction(c.id, d); toast({ type: 'success', title: 'Interaction logged' }); setMode(null); await refresh() }} /></div>
              )}
              {mode === 'task' && (
                <div className="mt-4"><AddTaskForm onCancel={() => setMode(null)}
                  onSubmit={async (d) => { await api.createTask({ ...d, contact_id: c.id, lead_id: c.leads?.[0]?.id }); toast({ type: 'success', title: 'Task added' }); setMode(null); await refresh() }} /></div>
              )}
              {draft && (
                <div className="mt-4 flex flex-col gap-2">
                  <Input label="Subject" value={draft.subject || ''} onChange={(e) => setDraft({ ...draft, subject: e.target.value })} />
                  <Textarea label="Body" rows={8} value={draft.body || ''} onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
                  <div className="flex gap-2 justify-end">
                    <Button size="sm" variant="ghost" onClick={() => setDraft(null)}>Discard</Button>
                    <Button size="sm" icon={Copy} onClick={() => { navigator.clipboard?.writeText(`${draft.subject}\n\n${draft.body}`); toast({ type: 'success', title: 'Copied' }) }}>Copy</Button>
                    {c.email && (
                      <a className={`inline-flex items-center gap-1.5 h-7 px-3 rounded-md text-sm font-medium bg-surface border border-border text-text-primary hover:bg-surface-2 ${FOCUS_RING}`}
                        href={`mailto:${c.email}?subject=${encodeURIComponent(draft.subject || '')}&body=${encodeURIComponent(draft.body || '')}`}>
                        <Mail size={16} aria-hidden="true" />Open in mail
                      </a>
                    )}
                  </div>
                </div>
              )}
            </Section>

            <Section title="Linked applications">
              {c.leads.length === 0 ? <p className="text-[13px] text-text-secondary">Not linked to an application yet.</p> : (
                <ul className="divide-y divide-border-subtle">
                  {c.leads.map((l) => (
                    <li key={l.id} className="flex items-center gap-2 py-2">
                      <Link to={`/pipeline/${l.id}`} className={`flex-1 min-w-0 text-sm text-text-primary hover:underline rounded-sm ${FOCUS_RING}`}>
                        <span className="font-medium">{l.company}</span> <span className="text-text-secondary">· {l.role}</span>
                      </Link>
                      <StageBadge stage={l.crm_stage} />
                      <Button size="sm" variant="ghost" icon={X} aria-label={`Unlink ${l.company}`} onClick={() => doUnlink(l.id)} />
                    </li>
                  ))}
                </ul>
              )}
              {leads.length > 0 && (
                <div className="flex gap-2 items-end mt-3">
                  <Select label="Link to application" value={linkLead} onChange={(e) => setLinkLead(e.target.value)} wrapperClassName="flex-1">
                    <option value="">Choose…</option>
                    {leads.filter((l) => !c.leads.some((x) => x.id === l.id)).map((l) => <option key={l.id} value={l.id}>{l.company} · {l.role}</option>)}
                  </Select>
                  <Button icon={Link2} disabled={!linkLead} onClick={doLink}>Link</Button>
                </div>
              )}
            </Section>

            {c.tasks.length > 0 && (
              <Section title="Tasks">
                <ul className="divide-y divide-border-subtle">{c.tasks.map((t) => <TaskRow key={t.id} task={t} onToggle={toggleTask} />)}</ul>
              </Section>
            )}

            <Section title="Activity">
              <ActivityList items={c.activities} empty="No activity with this contact yet." />
            </Section>
          </>
        )}
    </Drawer>
  )
}

export default function Contacts() {
  const { toast } = useToast()
  const [params, setParams] = useSearchParams()
  const segment = params.get('segment') || 'all'
  const selectedId = params.get('id') ? Number(params.get('id')) : null
  const [q, setQ] = useState('')
  const [debouncedQ, setDebouncedQ] = useState('')
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [leads, setLeads] = useState([])
  const [adding, setAdding] = useState(false)
  const [importing, setImporting] = useState(false)

  const setParam = (k, v) => {
    const next = new URLSearchParams(params)
    if (v == null || v === '' || (k === 'segment' && v === 'all')) next.delete(k); else next.set(k, String(v))
    setParams(next, { replace: true })
  }

  useEffect(() => { const t = setTimeout(() => setDebouncedQ(q), 250); return () => clearTimeout(t) }, [q])

  const load = useCallback(async () => {
    setError(null)
    try { setData(await api.getContacts({ q: debouncedQ, segment })) } catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [debouncedQ, segment])
  useEffect(() => { load() }, [load])
  useEffect(() => { api.getPipeline().then((r) => setLeads(r.leads || [])).catch(() => {}) }, [])

  const runImport = async () => {
    setImporting(true)
    try {
      const r = await api.importContacts()
      toast({ type: 'success', title: 'Import complete', description: r.message })
      await load()
    } catch (e) { toast({ type: 'error', title: 'Import failed', description: e.message }) } finally { setImporting(false) }
  }

  const contacts = data?.contacts || []
  const counts = data?.counts || {}
  const filtered = debouncedQ || segment !== 'all'

  const nextStep = (c) => {
    if (c.next_task) return `${c.next_task.title}${c.next_task.due ? ` · ${fmtDate(c.next_task.due)}` : ''}`
    if (c.needs_follow_up) return 'Follow up'
    return '—'
  }

  const table = (
    <table className="w-full text-[13px]">
      <thead>
        <tr className="bg-surface-2 text-xs font-medium text-text-secondary text-left">
          <th scope="col" className="px-4 h-9 font-medium">Name</th>
          <th scope="col" className="px-4 h-9 font-medium">Company</th>
          <th scope="col" className="px-4 h-9 font-medium">Role</th>
          <th scope="col" className="px-4 h-9 font-medium text-right">Applications</th>
          <th scope="col" className="px-4 h-9 font-medium">Last contacted</th>
          <th scope="col" className="px-4 h-9 font-medium">Next step</th>
        </tr>
      </thead>
      <tbody>
        {contacts.map((c) => {
          const sel = c.id === selectedId
          return (
            <tr key={c.id} aria-selected={sel}
              className={`group h-11 border-t border-border-subtle cursor-pointer ${sel ? 'bg-accent-subtle shadow-[inset_2px_0_0_var(--accent)]' : 'hover:bg-surface-2'}`}
              onClick={() => setParam('id', c.id)}>
              <td className="px-4">
                <button type="button" className={`text-left rounded-sm ${FOCUS_RING}`} onClick={(e) => { e.stopPropagation(); setParam('id', c.id) }}>
                  <span className="block text-sm font-medium text-text-primary">{c.name}</span>
                  <span className="block text-xs text-text-secondary">{relationshipLabel(c.relationship)}</span>
                </button>
              </td>
              <td className="px-4 text-text-primary">{c.company || '—'}</td>
              <td className="px-4 text-text-secondary">{c.title || '—'}</td>
              <td className="px-4 text-right tabular-nums text-text-primary">{c.leads.length}</td>
              <td className="px-4 tabular-nums text-text-secondary">{c.last_contacted ? fmtDate(c.last_contacted) : 'Never'}</td>
              <td className={`px-4 ${c.needs_follow_up ? 'text-warning' : 'text-text-secondary'}`}>{nextStep(c)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )

  return (
    <div className="pb-10">
      <PageHeader
        title="Contacts"
        purpose="Recruiters, hiring managers and referrals tied to your applications."
        actions={<>
          <Button icon={Download} loading={importing} onClick={runImport}>Import from outreach</Button>
          <Button variant="primary" icon={Plus} onClick={() => setAdding(true)}>Add contact</Button>
        </>}
      />

      <div className="px-8 mt-6 flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-2" role="group" aria-label="Segments">
          {SEGMENTS.map((s) => (
            <Chip key={s.key} selected={segment === s.key} count={counts[s.key]} onClick={() => setParam('segment', s.key)}>{s.label}</Chip>
          ))}
        </div>
        <div className="relative ml-auto w-72">
          <Search size={14} aria-hidden="true" className="absolute left-3 top-1/2 -translate-y-1/2 text-text-tertiary" />
          <label htmlFor="contact-search" className="sr-only">Search contacts</label>
          <input id="contact-search" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, company, email"
            className="w-full h-9 pl-8 pr-3 bg-surface border border-border rounded-md text-sm text-text-primary placeholder:text-text-tertiary hover:border-text-tertiary focus:outline-none focus:border-accent focus:shadow-[0_0_0_3px_var(--focus-ring)]" />
        </div>
      </div>

      <div className="mx-8 mt-4 bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] overflow-hidden" aria-busy={loading}>
        {loading ? <div className="p-4"><Skeleton rows={6} height={44} label="Loading contacts" /></div>
          : error ? <ErrorState title="Couldn't load contacts" description={error} onRetry={() => { setLoading(true); load() }} />
          : contacts.length === 0 ? (
            filtered
              ? <EmptyState icon={Search} title="No matches for these filters" description="Try a different search or segment."
                  action={{ label: 'Clear filters', onClick: () => { setQ(''); setParam('segment', 'all') } }} />
              : <EmptyState icon={Users} title="No contacts yet"
                  description="Import the people you've already emailed, or add a recruiter or referral by hand."
                  action={{ label: 'Import from outreach', onClick: runImport, disabled: importing }} />
          ) : <div className="overflow-x-auto">{table}</div>}
      </div>

      <Modal open={adding} title="Add contact" onClose={() => setAdding(false)}>
        <ContactForm leads={leads} submitLabel="Add contact" onCancel={() => setAdding(false)}
          onSubmit={async (d) => {
            const r = await api.createContact(d)
            toast({ type: 'success', title: 'Contact added' })
            setAdding(false); await load(); setParam('id', r.contact.id)
          }} />
      </Modal>

      {selectedId && <ContactDrawer contactId={selectedId} leads={leads} onClose={() => setParam('id', null)} onChanged={load} />}
    </div>
  )
}
