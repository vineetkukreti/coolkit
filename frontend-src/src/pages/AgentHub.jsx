import { useState, useEffect, useCallback } from 'react'
import { Link } from 'react-router-dom'
import {
  Bot, ListChecks, Plug, History, Loader2, Play, Check, X, Globe, Terminal, ChevronDown, ChevronRight, Save,
  AlertTriangle, ExternalLink, Users,
} from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import PageTabs, { useTabState } from '../components/PageTabs'
import { Skeleton, EmptyState, ErrorState, primaryBtn, secondaryBtn } from '../components/ui/States'

const CARD = 'bg-surface border border-border rounded-xl p-5'
const INPUT = 'w-full bg-surface-2 border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder-text-tertiary focus:outline-none focus:border-accent'
const LABEL = 'block text-[11px] uppercase tracking-wide text-text-secondary mb-1'
const RUNNER_LABEL = { builtin: 'Built-in AI (your AI engine)', claude: 'Claude Code CLI', codex: 'Codex CLI', agy: 'Antigravity CLI (agy)' }
const STATUS_CLS = {
  queued: 'bg-surface-2 text-text-secondary', running: 'bg-info-bg text-info',
  needs_review: 'bg-warning-bg text-warning', done: 'bg-success-bg text-success', failed: 'bg-danger-bg text-danger',
}

function StatusPill({ run }) {
  const label = run.status === 'done' && run.review_decision ? run.review_decision : run.status.replace('_', ' ')
  return <span className={`text-[11px] px-2 py-0.5 rounded-full capitalize ${STATUS_CLS[run.status]}`}>{label}</span>
}

function useConnectors() {
  const [state, setState] = useState({ loading: true, error: '', data: null })
  const fetchIt = useCallback(() => api.getAgentConnectors()
    .then((r) => setState({ loading: false, error: '', data: r }))
    .catch((e) => setState({ loading: false, error: e.message, data: null })), [])
  const reload = useCallback(() => {
    setState((s) => ({ ...s, loading: true, error: '' }))
    fetchIt()
  }, [fetchIt])
  useEffect(() => { fetchIt() }, [fetchIt])
  return [state, reload]
}

function RunOutput({ run }) {
  const out = run.output
  if (run.status === 'failed') return <p className="text-xs text-danger">{run.error}</p>
  if (!out) return <p className="text-xs text-text-tertiary">No output yet.</p>
  return (
    <div className="space-y-2 text-xs text-text-secondary">
      {out.fallback_reason && <p className="text-warning">CLI runner failed, used built-in AI instead: {out.fallback_reason}</p>}
      {out.email && (
        <div className="rounded-lg border border-border p-3">
          <p><span className="text-text-tertiary">To:</span> {out.email.to || '(no recipient)'}</p>
          <p><span className="text-text-tertiary">Subject:</span> {out.email.subject}</p>
          <pre className="whitespace-pre-wrap mt-2 font-sans">{out.email.body}</pre>
          {out.draft_outreach_id && <p className="mt-2 text-success">Saved as draft #{out.draft_outreach_id} in <Link className="underline" to="/outreach">Outreach</Link> — not sent.</p>}
        </div>
      )}
      {out.emails && out.emails.map((e, i) => (
        <div key={i} className="rounded-lg border border-border p-3">
          <p><span className="text-text-tertiary">To:</span> {e.to}</p>
          <p><span className="text-text-tertiary">Subject:</span> {e.subject}</p>
          <pre className="whitespace-pre-wrap mt-2 font-sans">{e.body}</pre>
        </div>
      ))}
      {out.draft_outreach_ids && <p className="text-success">{out.draft_outreach_ids.length} drafts saved in <Link className="underline" to="/outreach">Outreach</Link> — not sent.</p>}
      {out.text && <pre className="whitespace-pre-wrap font-sans">{out.text}</pre>}
      {out.latex && <textarea readOnly rows={8} className={`${INPUT} font-mono text-[11px]`} value={out.latex} />}
      {out.data && <pre className="whitespace-pre-wrap font-mono text-[11px] max-h-96 overflow-auto">{JSON.stringify(out.data, null, 2)}</pre>}
      {out.sources?.length > 0 && (
        <div>
          <p className="text-info font-medium">Web-sourced — pages read:</p>
          <ul>{out.sources.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer noopener" className="text-info hover:underline inline-flex items-center gap-1">{s.title || s.url} <ExternalLink size={10} /></a></li>)}</ul>
        </div>
      )}
      {out.sources && out.sources.length === 0 && <p className="text-warning">Web research was unavailable for this run; output is not web-sourced.</p>}
    </div>
  )
}

// ─── Agents ────────────────────────────────────────────────────────────────

function AgentsTab({ onStarted }) {
  const { toast } = useToast()
  const [catalog, setCatalog] = useState(null)
  const [error, setError] = useState('')
  const [open, setOpen] = useState(null)
  const [form, setForm] = useState({})
  const [runner, setRunner] = useState('')
  const [busy, setBusy] = useState(false)
  const [conn] = useConnectors()

  const load = useCallback(() => {
    setError('')
    api.getAgentCatalog().then((r) => setCatalog(r.agents)).catch((e) => setError(e.message))
  }, [])
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!conn.data) return
    const c = conn.data.connectors
    setRunner(c.ai_engine && c.ai_engine !== 'api' && c.cli_runners_allowed ? c.ai_engine : c.default_runner)
  }, [conn.data])

  const installed = new Set((conn.data?.clis || []).filter((c) => c.installed).map((c) => c.name))
  const allowed = conn.data?.connectors.cli_runners_allowed
  const runnerOptions = ['builtin', ...['claude', 'codex', 'agy'].filter((r) => installed.has(r) && allowed)]

  const start = async (agent) => {
    setBusy(true)
    try {
      const r = await api.createAgentRun({ agent: agent.id, inputs: form, runner })
      toast({ title: r.message, description: agent.outbound ? 'It will wait for your approval — nothing is sent automatically.' : undefined, type: 'success' })
      setForm({}); setOpen(null)
      onStarted()
    } catch (e) {
      toast({ title: `Couldn't start ${agent.name}`, description: e.message, type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  if (error) return <ErrorState title="Could not load agents" description={error} onRetry={load} />
  if (!catalog) return <Skeleton rows={6} height={64} label="Loading agents…" />
  return (
    <div className="space-y-4">
    <Squads runner={runner} onStarted={onStarted} />
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {catalog.map((a) => (
        <div key={a.id} className={CARD}>
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-text-primary flex items-center gap-2">
                {a.name}
                {a.outbound && <span className="text-[10px] px-1.5 py-0.5 rounded bg-warning-bg text-warning">Needs approval</span>}
                {a.uses_browser && <span className="text-[10px] px-1.5 py-0.5 rounded bg-info-bg text-info">Web</span>}
              </p>
              <p className="text-xs text-text-secondary mt-1">{a.description}</p>
              <p className="text-[11px] text-text-tertiary mt-1">Output: {a.output}</p>
            </div>
            <button type="button" className={secondaryBtn} onClick={() => { setOpen(open === a.id ? null : a.id); setForm({}) }}>
              {open === a.id ? 'Close' : 'Configure'}
            </button>
          </div>
          {open === a.id && (
            <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); start(a) }}>
              {a.fields.map((f) => (
                <label key={f.key} className="block">
                  <span className={LABEL}>{f.label}{f.required && ' *'}</span>
                  {f.type === 'textarea'
                    ? <textarea rows={4} className={INPUT} value={form[f.key] || ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />
                    : <input className={INPUT} required={f.required} value={form[f.key] || ''} onChange={(e) => setForm({ ...form, [f.key]: e.target.value })} />}
                </label>
              ))}
              <label className="block">
                <span className={LABEL}>Runner</span>
                <select className={INPUT} value={runner} onChange={(e) => setRunner(e.target.value)}>
                  {runnerOptions.map((r) => <option key={r} value={r}>{RUNNER_LABEL[r]}</option>)}
                </select>
                {['resume_tailor', 'email_drafter'].includes(a.id) && <span className="text-[11px] text-text-tertiary">This agent uses coolkit's built-in service regardless of runner.</span>}
              </label>
              <button type="submit" className={primaryBtn} disabled={busy}>
                {busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />} Run
              </button>
            </form>
          )}
        </div>
      ))}
    </div>
    </div>
  )
}

// ─── Runs & approvals ──────────────────────────────────────────────────────

function useRuns(status) {
  const [runs, setRuns] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(() => api.getAgentRuns(status)
    .then((r) => { setRuns(r.runs); setError('') })
    .catch((e) => setError(e.message)), [status])
  const active = (runs || []).some((r) => r.status === 'queued' || r.status === 'running')
  useEffect(() => { load() }, [load])
  useEffect(() => {
    if (!active) return undefined
    const t = setInterval(load, 3000)
    return () => clearInterval(t)
  }, [active, load])
  return { runs, error, load }
}

function RunsTab({ goAgents }) {
  const { runs, error, load } = useRuns('')
  const [open, setOpen] = useState(null)
  if (error && !runs) return <ErrorState title="Could not load runs" description={error} onRetry={load} />
  if (!runs) return <Skeleton rows={5} label="Loading runs…" />
  if (!runs.length) return <EmptyState icon={History} title="No agent runs yet" description="Runs appear here with live status." action={{ label: 'Run an agent', onClick: goAgents, icon: Play }} />
  return (
    <div className="space-y-2">
      {runs.map((r) => (
        <div key={r.id} className={CARD.replace('p-5', 'p-3')}>
          <button type="button" className="w-full flex items-center gap-3 text-left" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
            {open === r.id ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            <span className="text-sm text-text-primary w-40">{r.agent.replace('_', ' ')}</span>
            <StatusPill run={r} />
            {(r.status === 'running' || r.status === 'queued') && <Loader2 size={12} className="animate-spin text-info" />}
            <span className="text-xs text-text-secondary truncate flex-1">{Object.values(r.input).filter(Boolean).join(' · ')}</span>
            <span className="text-[11px] text-text-tertiary">{r.runner}{r.cost_usd != null && ` · $${r.cost_usd.toFixed(4)}`}</span>
            <span className="text-[11px] text-text-tertiary w-36 text-right">{r.finished_at || r.started_at || r.created_at} UTC</span>
          </button>
          {open === r.id && <div className="mt-3 pl-6"><RunOutput run={r} /></div>}
        </div>
      ))}
    </div>
  )
}

function BatchApprovalCard({ run, onDone }) {
  const { toast } = useToast()
  const [emails, setEmails] = useState(run.output?.emails || [])
  const [keep, setKeep] = useState(() => new Set((run.output?.emails || []).map((_, i) => i)))
  const [busy, setBusy] = useState('')
  const decide = async (decision) => {
    setBusy(decision)
    try {
      const chosen = emails.filter((_, i) => keep.has(i))
      const r = await api.reviewAgentRun(run.id, decision === 'approved' ? { decision, edited_output: { emails: chosen } } : { decision })
      toast({ title: r.message, type: 'success' })
      onDone()
    } catch (e) {
      toast({ title: 'Review failed', description: e.message, type: 'error' })
    } finally {
      setBusy('')
    }
  }
  const set = (i, k, v) => setEmails(emails.map((e, j) => (j === i ? { ...e, [k]: v } : e)))
  return (
    <div className={`${CARD} xl:col-span-2`}>
      <p className="text-sm text-text-primary font-semibold">Batch outreach <span className="text-xs text-text-tertiary font-normal">#{run.id} · {emails.length} emails written in one AI call</span></p>
      <div className="mt-3 space-y-3">
        {emails.map((e, i) => (
          <div key={i} className={`rounded-lg border p-3 ${keep.has(i) ? 'border-border' : 'border-border opacity-50'}`}>
            <label className="flex items-center gap-2 text-xs text-text-secondary mb-2">
              <input type="checkbox" checked={keep.has(i)} onChange={() => { const n = new Set(keep); n.has(i) ? n.delete(i) : n.add(i); setKeep(n) }} />
              Keep · {e.to}
            </label>
            <input className={`${INPUT} mb-2`} value={e.subject} onChange={(ev) => set(i, 'subject', ev.target.value)} aria-label={`Subject for ${e.to}`} />
            <textarea rows={6} className={INPUT} value={e.body} onChange={(ev) => set(i, 'body', ev.target.value)} aria-label={`Body for ${e.to}`} />
          </div>
        ))}
      </div>
      <p className="text-[11px] text-text-tertiary mt-2">Approving saves the kept emails as drafts in Outreach. Nothing is sent.</p>
      <div className="flex gap-2 mt-3">
        <button type="button" className={primaryBtn} disabled={!!busy || keep.size === 0} onClick={() => decide('approved')}>{busy === 'approved' ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Approve {keep.size}</button>
        <button type="button" className={secondaryBtn} disabled={!!busy} onClick={() => decide('rejected')}>{busy === 'rejected' ? <Loader2 size={14} className="animate-spin" /> : <X size={14} />} Reject all</button>
      </div>
    </div>
  )
}

function Squads({ runner, onStarted }) {
  const { toast } = useToast()
  const [squads, setSquads] = useState([])
  const [role, setRole] = useState('')
  const [busy, setBusy] = useState('')
  useEffect(() => { api.getAgentSquads().then((r) => setSquads(r.squads || [])).catch(() => {}) }, [])
  if (!squads.length) return null
  const spawn = async (s) => {
    setBusy(s.id)
    try {
      const r = await api.spawnAgentSquad(s.id, { inputs: role ? { role } : {}, runner })
      toast({ title: r.message, description: 'They run in parallel — results appear under Runs.', type: 'success' })
      onStarted()
    } catch (e) {
      toast({ title: `Couldn't start ${s.name}`, description: e.message, type: 'error' })
    } finally {
      setBusy('')
    }
  }
  return (
    <div className={CARD}>
      <p className="text-sm font-semibold text-text-primary flex items-center gap-2"><Users size={16} className="text-accent" /> Spawn a squad</p>
      <p className="text-xs text-text-secondary mt-1">Several agents start at once and work in parallel. With a coding-agent runner they search the web themselves and cite sources.</p>
      <div className="flex flex-wrap items-end gap-3 mt-3">
        <label className="block flex-1 min-w-[220px]"><span className={LABEL}>Role (blank = your target roles)</span>
          <input className={INPUT} value={role} onChange={(e) => setRole(e.target.value)} placeholder="Forward Deployed Engineer" /></label>
        {squads.map((s) => (
          <button key={s.id} type="button" className={primaryBtn} disabled={!!busy} onClick={() => spawn(s)} title={s.agent_names.join(', ')}>
            {busy === s.id ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />} {s.name}
          </button>
        ))}
      </div>
      <p className="text-[11px] text-text-tertiary mt-2">{squads.map((s) => `${s.name}: ${s.agent_names.join(' + ')}`).join(' · ')}</p>
    </div>
  )
}

function ApprovalCard({ run, onDone }) {
  const { toast } = useToast()
  const [email, setEmail] = useState(run.output?.email || { to: '', subject: '', body: '' })
  const [busy, setBusy] = useState('')
  const decide = async (decision) => {
    setBusy(decision)
    try {
      const r = await api.reviewAgentRun(run.id, decision === 'approved' ? { decision, edited_output: { email } } : { decision })
      toast({ title: r.message, type: 'success' })
      onDone()
    } catch (e) {
      toast({ title: 'Review failed', description: e.message, type: 'error' })
    } finally {
      setBusy('')
    }
  }
  return (
    <div className={CARD}>
      <p className="text-sm text-text-primary font-semibold">{run.agent.replace('_', ' ')} <span className="text-xs text-text-tertiary font-normal">#{run.id} · {run.finished_at} UTC</span></p>
      <div className="mt-3 space-y-2">
        <label className="block"><span className={LABEL}>To</span><input className={INPUT} value={email.to} onChange={(e) => setEmail({ ...email, to: e.target.value })} /></label>
        <label className="block"><span className={LABEL}>Subject</span><input className={INPUT} value={email.subject} onChange={(e) => setEmail({ ...email, subject: e.target.value })} /></label>
        <label className="block"><span className={LABEL}>Body</span><textarea rows={8} className={INPUT} value={email.body} onChange={(e) => setEmail({ ...email, body: e.target.value })} /></label>
      </div>
      <p className="text-[11px] text-text-tertiary mt-2">Approving never sends. With a recipient it is saved as a draft in Outreach for you to send.</p>
      <div className="flex gap-2 mt-3">
        <button type="button" className={primaryBtn} disabled={!!busy} onClick={() => decide('approved')}>{busy === 'approved' ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Approve</button>
        <button type="button" className={secondaryBtn} disabled={!!busy} onClick={() => decide('rejected')}>{busy === 'rejected' ? <Loader2 size={14} className="animate-spin" /> : <X size={14} />} Reject</button>
      </div>
    </div>
  )
}

function ApprovalsTab() {
  const { runs, error, load } = useRuns('needs_review')
  if (error && !runs) return <ErrorState title="Could not load approvals" description={error} onRetry={load} />
  if (!runs) return <Skeleton rows={3} height={120} label="Loading approvals…" />
  if (!runs.length) return <EmptyState icon={ListChecks} title="Nothing to approve" description="Agents that would contact someone (emails, follow-ups) stop here for your review." />
  return <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">{runs.map((r) => (r.output?.emails ? <BatchApprovalCard key={r.id} run={r} onDone={load} /> : <ApprovalCard key={r.id} run={r} onDone={load} />))}</div>
}

// ─── Connectors ────────────────────────────────────────────────────────────

function ConnectorsTab() {
  const { toast } = useToast()
  const [conn, reload] = useConnectors()
  const [form, setForm] = useState(null)
  const [saving, setSaving] = useState(false)
  const [test, setTest] = useState({ busy: false, result: null, error: '' })

  useEffect(() => {
    if (conn.data) {
      const c = conn.data.connectors
      setForm({ browser_provider: c.browser_provider, obscura_cdp_url: c.obscura_cdp_url, obscura_api_key: '',
        default_runner: c.default_runner, agy_template: c.agy_template })
    }
  }, [conn.data])

  if (conn.error) return <ErrorState title="Could not load connectors" description={conn.error} onRetry={reload} />
  if (conn.loading || !form) return <Skeleton rows={4} height={72} label="Loading connectors…" />
  const c = conn.data.connectors
  const clis = conn.data.clis

  const save = async () => {
    setSaving(true)
    const payload = { ...form }
    if (!payload.obscura_api_key) delete payload.obscura_api_key
    try {
      await api.saveAgentConnectors(payload)
      toast({ title: 'Connectors saved', type: 'success' })
      reload()
    } catch (e) {
      toast({ title: "Couldn't save connectors", description: e.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const runTest = async () => {
    setTest({ busy: true, result: null, error: '' })
    try {
      const r = await api.testAgentBrowser({ provider: form.browser_provider, obscura_cdp_url: form.obscura_cdp_url, obscura_api_key: form.obscura_api_key || undefined })
      setTest({ busy: false, result: r, error: '' })
    } catch (e) {
      setTest({ busy: false, result: null, error: e.message })
    }
  }

  return (
    <div className="space-y-5 max-w-3xl">
      <div className={CARD}>
        <p className="text-sm font-semibold text-text-primary flex items-center gap-2"><Globe size={14} /> Browser provider (public-web research)</p>
        <p className="text-xs text-text-secondary mt-1">Used only by Market scout, Company deep-dive and Market Intel web refresh. Your logged-in LinkedIn browser is never used here.</p>
        <div className="mt-3 space-y-2">
          {[['playwright', 'coolkit Playwright (default)', 'A fresh headless Chromium on this server, closed after each task.'],
            ['obscura', 'Obscura', 'Open-source headless browser for agents (CDP-compatible). Self-host with Docker or use a hosted endpoint.']].map(([v, l, d]) => (
            <label key={v} className="flex items-start gap-2 text-sm text-text-primary cursor-pointer">
              <input type="radio" name="bp" className="mt-1 accent-accent" checked={form.browser_provider === v} onChange={() => setForm({ ...form, browser_provider: v })} />
              <span>{l}<span className="block text-xs text-text-secondary">{d}</span></span>
            </label>
          ))}
        </div>
        {form.browser_provider === 'obscura' && (
          <div className="mt-4 space-y-3">
            <label className="block"><span className={LABEL}>CDP WebSocket URL</span>
              <input className={INPUT} placeholder="ws://127.0.0.1:9222" value={form.obscura_cdp_url} onChange={(e) => setForm({ ...form, obscura_cdp_url: e.target.value })} /></label>
            <label className="block"><span className={LABEL}>API key / CDP token (optional)</span>
              <input type="password" autoComplete="off" className={INPUT} placeholder={c.obscura_api_key_set ? `Saved ${c.obscura_api_key_masked} — leave blank to keep` : 'Not set'}
                value={form.obscura_api_key} onChange={(e) => setForm({ ...form, obscura_api_key: e.target.value })} /></label>
            <p className="text-[11px] text-text-tertiary">Self-host: <code>docker run -d -p 127.0.0.1:9222:9222 -e OBSCURA_CDP_TOKEN h4ckf0r0day/obscura</code> · <a className="text-text-primary underline hover:text-text-secondary" href="https://github.com/h4ckf0r0day/obscura" target="_blank" rel="noreferrer noopener">github.com/h4ckf0r0day/obscura</a>. The token is sent as a Bearer header (unverified against Obscura).</p>
          </div>
        )}
        <div className="flex items-center gap-2 mt-4">
          <button type="button" className={secondaryBtn} onClick={runTest} disabled={test.busy}>
            {test.busy ? <><Loader2 size={14} className="animate-spin" /> Opening example.com…</> : 'Test connection'}
          </button>
          {test.result && <span className="text-xs text-success">{test.result.message} ({test.result.latency_ms} ms)</span>}
          {test.error && <span role="alert" className="text-xs text-danger">{test.error}</span>}
        </div>
      </div>

      <div className={CARD}>
        <p className="text-sm font-semibold text-text-primary flex items-center gap-2"><Terminal size={14} /> Coding-agent CLIs</p>
        {!c.cli_runners_allowed && (
          <p className="text-xs text-warning mt-2 flex items-start gap-1"><AlertTriangle size={12} className="mt-0.5" /> CLI runners use the server's installed CLIs and their logins, so they are disabled for this account on a shared server. The built-in AI is used instead.</p>
        )}
        <table className="w-full text-xs mt-3">
          <thead><tr className="text-left text-text-tertiary"><th className="py-1">CLI</th><th>Status</th><th>Version</th><th>Invocation</th></tr></thead>
          <tbody>
            {clis.map((x) => (
              <tr key={x.name} className="border-t border-border text-text-secondary">
                <td className="py-2">{RUNNER_LABEL[x.name]}</td>
                <td>{x.installed ? <span className="text-success">Installed</span> : <span className="text-text-tertiary">Not found on PATH</span>}</td>
                <td className="font-mono">{x.version || x.error || '—'}</td>
                <td className="font-mono text-[11px]">{x.name === 'claude' ? 'claude -p <prompt> --output-format json' : x.name === 'codex' ? 'codex exec <prompt>' : 'template below (unverified)'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <label className="block mt-4"><span className={LABEL}>agy command template <span className="normal-case text-warning">unverified</span></span>
          <input className={`${INPUT} font-mono`} value={form.agy_template} onChange={(e) => setForm({ ...form, agy_template: e.target.value })} />
          <span className="text-[11px] text-text-tertiary">Must start with <code>agy</code> and contain <code>{'{prompt}'}</code>. Runs without a shell; the prompt is passed as one argument.</span>
        </label>
        <label className="block mt-4"><span className={LABEL}>Default runner</span>
          <select className={INPUT} value={form.default_runner} onChange={(e) => setForm({ ...form, default_runner: e.target.value })}>
            <option value="builtin">{RUNNER_LABEL.builtin}</option>
            {clis.filter((x) => x.installed && c.cli_runners_allowed).map((x) => <option key={x.name} value={x.name}>{RUNNER_LABEL[x.name]}</option>)}
          </select>
          <span className="text-[11px] text-text-tertiary">If a CLI run fails, the built-in AI is used as fallback and the run says so.</span>
        </label>
      </div>

      <button type="button" className={primaryBtn} onClick={save} disabled={saving}>
        {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save connectors
      </button>
    </div>
  )
}

export default function AgentHub() {
  const [tab, setTab] = useTabState('agents')
  const [pending, setPending] = useState(0)
  useEffect(() => {
    api.getAgentRuns('needs_review').then((r) => setPending(r.runs.length)).catch(() => {})
  }, [tab])
  const tabs = [
    { key: 'agents', label: 'Agents', icon: Bot },
    { key: 'runs', label: 'Run log', icon: History },
    { key: 'approvals', label: `Approvals${pending ? ` (${pending})` : ''}`, icon: ListChecks },
    { key: 'connectors', label: 'Connectors', icon: Plug },
  ]
  return (
    <div className="flex flex-col h-full">
      <div className="px-10 pt-8 pb-0">
        <h1 className="text-2xl font-semibold text-fg-primary">Agent Hub</h1>
        <p className="text-sm text-fg-muted mt-1">Run research and drafting agents. Anything that would contact someone waits for your approval.</p>
        <div className="mt-4"><PageTabs tabs={tabs} activeTab={tab} onTabChange={setTab} /></div>
      </div>
      <div className="flex-1 overflow-y-auto px-10 py-6">
        {tab === 'agents' && <AgentsTab onStarted={() => setTab('runs')} />}
        {tab === 'runs' && <RunsTab goAgents={() => setTab('agents')} />}
        {tab === 'approvals' && <ApprovalsTab />}
        {tab === 'connectors' && <ConnectorsTab />}
      </div>
    </div>
  )
}
