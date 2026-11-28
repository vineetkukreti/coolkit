import { useCallback, useEffect, useMemo, useState } from 'react'
import { Plus, Trash2, ArrowUp, ArrowDown, Sparkles, Mail, Clock, StopCircle, Users, Play, Check, X, ShieldCheck, ListChecks } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Button, Input, Textarea, Select, Badge, Card, Skeleton, EmptyState, ErrorState } from '../ui'

const STEP_LABEL = { email: 'Email', wait: 'Wait', stop_if_replied: 'Stop if replied' }
const STEP_ICON = { email: Mail, wait: Clock, stop_if_replied: StopCircle }
const VARS = ['{first_name}', '{company}', '{role}']

function useLoad(fn, deps = []) {
  const [state, setState] = useState({ loading: true, error: null, data: null })
  const load = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: null }))
    return fn().then((data) => setState({ loading: false, error: null, data }))
      .catch((error) => setState({ loading: false, error, data: null }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { load() }, [load])
  return [state, load]
}

const stepFields = ({ step_type, wait_days, subject, body }) =>
  step_type === 'email' ? { step_type, subject, body } : step_type === 'wait' ? { step_type, wait_days } : { step_type }

const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)

/** KPI strip: last 30 days. */
export function OutreachKpis() {
  const [{ loading, error, data }, reload] = useLoad(() => api.getOutreachKpis(30))
  if (error) return <div className="px-8 pt-4"><ErrorState title="Couldn't load outreach numbers" description={error.message} onRetry={reload} /></div>
  const items = [
    ['Sent', data?.sent], ['Reply rate', pct(data?.reply_rate)], ['Positive replies', data?.positive_replies], ['Bounces', data?.bounces],
  ]
  return (
    <section aria-label="Outreach, last 30 days" aria-busy={loading || undefined} className="px-8 pt-6">
      <dl className="grid grid-cols-2 md:grid-cols-4 gap-4">
        {items.map(([label, value]) => (
          <div key={label} className="bg-surface rounded-lg border border-[var(--card-border)] shadow-[var(--card-shadow)] px-5 py-4">
            <dt className="text-[13px] text-text-secondary">{label}</dt>
            <dd className="text-2xl leading-8 font-semibold tabular-nums text-text-primary">
              {loading ? <span className="inline-block h-6 w-12 rounded-sm bg-surface-2 motion-safe:animate-pulse" /> : (value ?? 0)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-text-tertiary mt-2">Last 30 days, all outreach from your mailbox.</p>
    </section>
  )
}

/** Sequences tab: list, editor, enrol, review queue, guardrails. */
export default function Sequences() {
  const [{ loading, error, data }, reload] = useLoad(() => api.getSequences())
  const [selectedId, setSelectedId] = useState(null)
  const [queueKey, setQueueKey] = useState(0)
  const sequences = data?.sequences || []
  const selected = sequences.find((s) => s.id === selectedId) || sequences[0]

  return (
    <div className="px-8 py-6 flex flex-col gap-6">
      <ReviewQueue key={queueKey} onChange={reload} />
      <div className="grid grid-cols-1 lg:grid-cols-[280px_1fr] gap-6 items-start">
        <Card title="Sequences" padded>
          {loading ? <Skeleton rows={4} height={44} label="Loading sequences" /> : error ? (
            <ErrorState title="Couldn't load sequences" description={error.message} onRetry={reload} />
          ) : (
            <ul role="listbox" aria-label="Sequences" className="-mx-5 divide-y divide-border-subtle">
              {sequences.map((s) => {
                const sel = selected?.id === s.id
                return (
                  <li key={s.id} role="option" aria-selected={sel}>
                    <button type="button" onClick={() => setSelectedId(s.id)}
                      className={`w-full text-left px-5 py-3 focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-[var(--focus-outline)] focus-visible:-outline-offset-2 ${sel ? 'bg-accent-subtle shadow-[inset_2px_0_0_var(--accent)]' : 'hover:bg-surface-2'}`}>
                      <span className="block text-sm font-medium text-text-primary">{s.name}</span>
                      <span className="flex items-center gap-2 mt-1 text-xs text-text-secondary">
                        <span className="tabular-nums">{s.steps.filter((x) => x.step_type === 'email').length} emails</span>
                        <span aria-hidden="true">·</span>
                        <span className="tabular-nums">{s.active} active</span>
                        {s.auto_send && <Badge tone="warning">Auto-send</Badge>}
                      </span>
                    </button>
                  </li>
                )
              })}
            </ul>
          )}
        </Card>
        {selected && <SequenceEditor key={selected.id + ':' + selected.updated_at} sequence={selected}
          onSaved={reload} onEnrolled={() => { reload(); setQueueKey((k) => k + 1) }} />}
      </div>
      <Guardrails />
    </div>
  )
}

function SequenceEditor({ sequence, onSaved, onEnrolled }) {
  const { toast } = useToast()
  const [name, setName] = useState(sequence.name)
  const [autoSend, setAutoSend] = useState(sequence.auto_send)
  const [steps, setSteps] = useState(() => sequence.steps.map(stepFields))
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [contacts, setContacts] = useState([])
  const [previewKey, setPreviewKey] = useState('')
  const [improving, setImproving] = useState(null)

  const dirty = useMemo(() => JSON.stringify([name, autoSend, steps]) !==
    JSON.stringify([sequence.name, sequence.auto_send, sequence.steps.map(stepFields)]), [name, autoSend, steps, sequence])

  useEffect(() => { api.getSequenceContacts().then((r) => setContacts(r.contacts || [])).catch(() => setContacts([])) }, [])
  const contact = contacts.find((c) => c.key === previewKey) || null

  const update = (i, patch) => setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)))
  const move = (i, d) => setSteps((s) => { const n = [...s]; const [x] = n.splice(i, 1); n.splice(i + d, 0, x); return n })
  const remove = (i) => setSteps((s) => s.filter((_, j) => j !== i))
  const add = (step_type) => setSteps((s) => [...s, step_type === 'email' ? { step_type, subject: '', body: '' } : step_type === 'wait' ? { step_type, wait_days: 3 } : { step_type }])

  const save = async () => {
    setSaving(true); setSaveError('')
    try {
      await api.updateSequence(sequence.id, { name, auto_send: autoSend, steps })
      toast({ title: 'Sequence saved', type: 'success' })
      onSaved()
    } catch (e) { setSaveError(e.message) } finally { setSaving(false) }
  }

  const improve = async (i) => {
    setImproving(i)
    try {
      const r = await api.improveSequenceStep(steps[i].subject, steps[i].body)
      update(i, { subject: r.subject, body: r.body })
      toast({ title: 'Step rewritten. Review it, then save.', type: 'success' })
    } catch (e) {
      toast({ title: "Couldn't improve this step", description: e.message, type: 'error' })
    } finally { setImproving(null) }
  }

  return (
    <Card title="Edit sequence" action={<Button variant="primary" onClick={save} loading={saving} disabled={!dirty}>Save changes</Button>}>
      <div className="flex flex-col gap-4">
        {saveError && <p role="alert" className="rounded-md bg-danger-bg text-danger text-sm p-3">{saveError}</p>}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} />
          <Select label="Preview with contact" value={previewKey} onChange={(e) => setPreviewKey(e.target.value)}
            help={contacts.length ? 'Live preview fills {first_name}, {company} and {role}.' : 'No leads or contacts yet. Previews use placeholders.'}>
            <option value="">No contact (show placeholders)</option>
            {contacts.map((c) => <option key={c.key} value={c.key}>{c.name || c.email}{c.company ? ` · ${c.company}` : ''}</option>)}
          </Select>
        </div>
        <label className="flex items-start gap-2 text-sm text-text-primary">
          <input type="checkbox" checked={autoSend} onChange={(e) => setAutoSend(e.target.checked)} className="mt-0.5 accent-[var(--accent)]" />
          <span>
            Send automatically
            <span className="block text-xs text-text-secondary">Off by default. When off, every email waits in the review queue for you to approve. Guardrails apply either way.</span>
          </span>
        </label>

        <ol className="flex flex-col divide-y divide-border-subtle border-y border-border-subtle" aria-label="Steps">
          {steps.map((s, i) => {
            const Icon = STEP_ICON[s.step_type]
            return (
              <li key={i} className="py-4 flex flex-col gap-3">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs text-text-tertiary tabular-nums w-6">{i + 1}</span>
                  <Icon size={16} aria-hidden="true" className="text-text-secondary" />
                  <span className="text-sm font-medium text-text-primary">{STEP_LABEL[s.step_type]}</span>
                  {s.step_type === 'wait' && (
                    <span className="flex items-center gap-2 text-sm text-text-secondary">
                      <input type="number" min={1} max={60} aria-label={`Step ${i + 1} business days`} value={s.wait_days}
                        onChange={(e) => update(i, { wait_days: Number(e.target.value) })}
                        className="h-8 w-16 bg-surface border border-border rounded-md px-2 text-sm tabular-nums focus:outline-none focus:border-accent focus:shadow-[0_0_0_3px_var(--focus-ring)]" />
                      business days
                    </span>
                  )}
                  <span className="ml-auto flex items-center gap-1">
                    {s.step_type === 'email' && <Button size="sm" variant="ghost" icon={Sparkles} loading={improving === i} onClick={() => improve(i)}>Improve</Button>}
                    <Button size="sm" variant="ghost" icon={ArrowUp} aria-label={`Move step ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)} />
                    <Button size="sm" variant="ghost" icon={ArrowDown} aria-label={`Move step ${i + 1} down`} disabled={i === steps.length - 1} onClick={() => move(i, 1)} />
                    <Button size="sm" variant="destructive" icon={Trash2} aria-label={`Remove step ${i + 1}`} disabled={steps.length === 1} onClick={() => remove(i)} />
                  </span>
                </div>
                {s.step_type === 'email' && (
                  <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 pl-8">
                    <div className="flex flex-col gap-3">
                      <Input label="Subject" value={s.subject} onChange={(e) => update(i, { subject: e.target.value })} />
                      <Textarea label="Body" rows={6} value={s.body} onChange={(e) => update(i, { body: e.target.value })}
                        help={`Variables: ${VARS.join(', ')}`} />
                    </div>
                    <StepPreview subject={s.subject} body={s.body} contact={contact} />
                  </div>
                )}
              </li>
            )
          })}
        </ol>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" icon={Plus} onClick={() => add('email')}>Email</Button>
          <Button size="sm" icon={Plus} onClick={() => add('wait')}>Wait</Button>
          <Button size="sm" icon={Plus} onClick={() => add('stop_if_replied')}>Stop if replied</Button>
        </div>
        <p className="text-xs text-text-tertiary">Any reply or bounce stops the sequence for that person, even without a "Stop if replied" step.</p>
        <Enroll sequence={sequence} contacts={contacts} onEnrolled={onEnrolled} />
      </div>
    </Card>
  )
}

function StepPreview({ subject, body, contact }) {
  const [pv, setPv] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => {
      api.previewSequenceStep(subject, body, contact || {}).then(setPv).catch(() => setPv(null))
    }, 250)
    return () => clearTimeout(t)
  }, [subject, body, contact])
  return (
    <div aria-live="polite" className="rounded-md bg-surface-2 p-3 text-sm">
      <p className="text-xs font-medium text-text-secondary mb-2">Preview{contact ? ` for ${contact.name || contact.email}` : ''}</p>
      <p className="font-medium text-text-primary">{pv?.subject || subject || 'No subject'}</p>
      <p className="whitespace-pre-wrap text-text-primary mt-2">{pv?.body || body}</p>
      {pv?.missing?.length > 0 && (
        <p className="text-xs text-text-secondary mt-2">Missing for this contact: {pv.missing.join(', ')}. A generic fallback is used.</p>
      )}
    </div>
  )
}

function Enroll({ sequence, contacts, onEnrolled }) {
  const { toast } = useToast()
  const [picked, setPicked] = useState(() => new Set())
  const [busy, setBusy] = useState(false)
  const toggle = (k) => setPicked((s) => { const n = new Set(s); n.has(k) ? n.delete(k) : n.add(k); return n })
  const enroll = async () => {
    setBusy(true)
    try {
      const list = contacts.filter((c) => picked.has(c.key)).map((c) => ({ email: c.email, name: c.name, company: c.company, role: c.role, lead_id: c.lead_id }))
      const r = await api.enrollInSequence(sequence.id, list)
      await api.runSequences().catch(() => null)
      toast({ title: r.message, description: r.skipped?.length ? r.skipped.map((s) => `${s.email}: ${s.reason}`).slice(0, 3).join('; ') : undefined, type: r.enrolled ? 'success' : 'warning' })
      setPicked(new Set()); onEnrolled()
    } catch (e) {
      toast({ title: "Couldn't enrol contacts", description: e.message, type: 'error' })
    } finally { setBusy(false) }
  }
  return (
    <section aria-labelledby="enrol-h" className="border-t border-border-subtle pt-4">
      <div className="flex items-center justify-between gap-3 mb-2">
        <h4 id="enrol-h" className="text-sm font-medium text-text-primary flex items-center gap-2"><Users size={16} aria-hidden="true" /> Enrol leads and contacts</h4>
        <Button size="sm" icon={Play} onClick={enroll} loading={busy} disabled={!picked.size}>Enrol {picked.size || ''}</Button>
      </div>
      {contacts.length === 0 ? (
        <p className="text-sm text-text-secondary">No leads with an email address yet. Add one from Pipeline or email someone first.</p>
      ) : (
        <ul className="max-h-56 overflow-y-auto divide-y divide-border-subtle">
          {contacts.map((c) => (
            <li key={c.key}>
              <label className="flex items-center gap-3 py-2 text-sm cursor-pointer">
                <input type="checkbox" checked={picked.has(c.key)} onChange={() => toggle(c.key)} className="accent-[var(--accent)]" />
                <span className="text-text-primary">{c.name || c.email}</span>
                <span className="text-text-secondary text-[13px] truncate">{[c.company, c.role].filter(Boolean).join(' · ')}</span>
                <span className="ml-auto text-xs text-text-tertiary">{c.source === 'lead' ? 'Lead' : 'Contact'}</span>
              </label>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-text-tertiary mt-2">Drafts go to the review queue unless this sequence sends automatically.</p>
    </section>
  )
}

function ReviewQueue({ onChange }) {
  const { toast } = useToast()
  const [{ loading, error, data }, reload] = useLoad(async () => {
    await api.runSequences().catch(() => null) // advance due steps first
    return api.getSequenceQueue('open')
  })
  const [edits, setEdits] = useState({})
  const [busy, setBusy] = useState(null)
  const items = data?.items || []

  const act = async (item, kind) => {
    setBusy(item.id)
    try {
      if (kind === 'approve') {
        const e = edits[item.id] || {}
        const r = await api.approveSequenceDraft(item.id, e.subject ?? item.subject, e.body ?? item.body)
        toast({ title: r.message, type: r.sent ? 'success' : 'info' })
      } else {
        await api.skipSequenceDraft(item.id)
        toast({ title: 'Step skipped', type: 'info' })
      }
      reload(); onChange()
    } catch (e) {
      toast({ title: kind === 'approve' ? 'Not sent' : "Couldn't skip", description: e.message, type: 'error' })
    } finally { setBusy(null) }
  }

  return (
    <Card title={`Review queue${items.length ? ` (${items.length})` : ''}`} action={<Button size="sm" variant="ghost" onClick={reload}>Refresh</Button>}>
      {loading ? <Skeleton rows={2} height={72} label="Loading drafts" /> : error ? (
        <ErrorState title="Couldn't load the review queue" description={error.message} onRetry={reload} />
      ) : items.length === 0 ? (
        <EmptyState icon={ListChecks} title="Nothing to review" description="When a sequence step is due, its email appears here for you to edit and approve." />
      ) : (
        <ul className="-mx-5 divide-y divide-border-subtle">
          {items.map((it) => {
            const e = edits[it.id] || {}
            return (
              <li key={it.id} className="px-5 py-4 flex flex-col gap-3">
                <div className="flex flex-wrap items-center gap-2 text-[13px] text-text-secondary">
                  <span className="text-sm font-medium text-text-primary">{it.recipient_name || it.recipient_email}</span>
                  <span>{it.recipient_email}</span><span aria-hidden="true">·</span><span>{it.sequence_name}</span>
                  {it.status === 'approved' && <Badge tone="info">Approved, waiting</Badge>}
                  {it.reason && <span className="text-xs">{it.reason}</span>}
                </div>
                <Input label="Subject" value={e.subject ?? it.subject} onChange={(ev) => setEdits((s) => ({ ...s, [it.id]: { ...e, subject: ev.target.value } }))} />
                <Textarea label="Body" rows={5} value={e.body ?? it.body} onChange={(ev) => setEdits((s) => ({ ...s, [it.id]: { ...e, body: ev.target.value } }))} />
                <div className="flex gap-2">
                  <Button icon={Check} loading={busy === it.id} onClick={() => act(it, 'approve')}>Approve and send</Button>
                  <Button variant="ghost" icon={X} disabled={busy === it.id} onClick={() => act(it, 'skip')}>Skip step</Button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}

const TIMEZONES = (() => {
  try { return Intl.supportedValuesOf('timeZone') } catch { return ['UTC'] }
})()

function Guardrails() {
  const { toast } = useToast()
  const [{ loading, error, data }, reload] = useLoad(() => api.getOutreachGuardrails())
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [newSup, setNewSup] = useState('')
  useEffect(() => { if (data) setForm(data.guardrails) }, [data])
  const dirty = form && data && JSON.stringify(form) !== JSON.stringify(data.guardrails)

  const save = async () => {
    setSaving(true); setSaveError('')
    try {
      await api.saveOutreachGuardrails({ daily_cap: Number(form.daily_cap), window_start: form.window_start, window_end: form.window_end, timezone: form.timezone, skip_weekends: form.skip_weekends })
      toast({ title: 'Guardrails saved', type: 'success' }); reload()
    } catch (e) { setSaveError(e.message) } finally { setSaving(false) }
  }
  const addSup = async () => {
    try { await api.addSuppression(newSup.trim()); setNewSup(''); reload() } catch (e) { toast({ title: "Couldn't add", description: e.message, type: 'error' }) }
  }
  const removeSup = async (id) => {
    try { await api.removeSuppression(id); reload() } catch (e) { toast({ title: "Couldn't remove", description: e.message, type: 'error' }) }
  }

  return (
    <Card title={<span className="flex items-center gap-2"><ShieldCheck size={16} aria-hidden="true" /> Guardrails</span>}
      action={<Button onClick={save} loading={saving} disabled={!dirty}>Save guardrails</Button>}>
      {loading && !form ? <Skeleton rows={3} height={36} label="Loading guardrails" /> : error ? (
        <ErrorState title="Couldn't load guardrails" description={error.message} onRetry={reload} />
      ) : form && (
        <div className="flex flex-col gap-4">
          <p className="text-sm text-text-secondary">Checked on the server before every sequence email, including auto-send.</p>
          {saveError && <p role="alert" className="rounded-md bg-danger-bg text-danger text-sm p-3">{saveError}</p>}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <Input label="Daily cap" type="number" min={1} max={500} value={form.daily_cap} onChange={(e) => setForm({ ...form, daily_cap: e.target.value })} help="All emails from your mailbox per day" />
            <Input label="Window starts" type="time" value={form.window_start} onChange={(e) => setForm({ ...form, window_start: e.target.value })} />
            <Input label="Window ends" type="time" value={form.window_end} onChange={(e) => setForm({ ...form, window_end: e.target.value })} />
            <Select label="Timezone" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
              {[...new Set(['UTC', ...TIMEZONES])].map((tz) => <option key={tz} value={tz}>{tz}</option>)}
            </Select>
          </div>
          <label className="flex items-center gap-2 text-sm text-text-primary">
            <input type="checkbox" checked={form.skip_weekends} onChange={(e) => setForm({ ...form, skip_weekends: e.target.checked })} className="accent-[var(--accent)]" />
            Skip weekends
          </label>
          <p className="text-sm text-text-secondary">
            Never emails your own employer: {form.employer_domain
              ? <span className="font-medium text-text-primary">{form.employer_domain}</span>
              : <>no employer domain set. <a href="/settings?section=profile" className="underline text-text-primary">Add it in Settings</a>.</>}
          </p>
          <div className="border-t border-border-subtle pt-4">
            <h4 className="text-sm font-medium text-text-primary mb-2">Do not email (bounces, unsubscribes, manual)</h4>
            <div className="flex gap-2 items-end mb-3">
              <Input label="Email or domain" wrapperClassName="flex-1" value={newSup} onChange={(e) => setNewSup(e.target.value)} placeholder="name@company.com or company.com" />
              <Button onClick={addSup} disabled={!newSup.trim()}>Add</Button>
            </div>
            {data.suppression.length === 0 ? <p className="text-sm text-text-secondary">No suppressed addresses. Bounced addresses are blocked automatically.</p> : (
              <ul className="divide-y divide-border-subtle">
                {data.suppression.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2 text-sm">
                    <span className="text-text-primary">{s.value}</span>
                    <Badge>{s.reason}</Badge>
                    <Button size="sm" variant="ghost" className="ml-auto" onClick={() => removeSup(s.id)} aria-label={`Remove ${s.value}`}>Remove</Button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Card>
  )
}
