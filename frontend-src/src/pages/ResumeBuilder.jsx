import { useState, useEffect, useCallback, useRef } from 'react'
import {
  FileCode2, ScanSearch, Loader2, RefreshCw, Save, Sparkles, Copy, Check, Download, ExternalLink, Plus, Trash2, AlertTriangle,
} from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import { Skeleton, EmptyState, ErrorState, primaryBtn, secondaryBtn } from '../components/ui/States'

const CUSTOM = '__custom__'
const CARD = 'bg-surface border border-border rounded-xl p-5'
const INPUT = 'w-full bg-surface-2 border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder-text-tertiary focus:outline-none focus:border-accent'
const LABEL = 'block text-[11px] uppercase tracking-wide text-text-secondary mb-1'

const EMPTY_ITEM = {
  experience: { title: '', company: '', employment_type: '', start: '', end: '', location: '', bullets: [] },
  education: { school: '', degree: '', field: '', start: '', end: '', grade: '' },
  projects: { name: '', start: '', end: '', description: '', url: '', skills: [] },
}
const FIELDS = {
  experience: ['title', 'company', 'employment_type', 'location', 'start', 'end'],
  education: ['school', 'degree', 'field', 'grade', 'start', 'end'],
  projects: ['name', 'url', 'start', 'end'],
}

const isBrowserError = (msg = '') => /browser not (connected|running)|not logged in/i.test(msg)

function Field({ label, value, onChange, multiline, placeholder }) {
  return (
    <label className="block">
      <span className={LABEL}>{label}</span>
      {multiline ? (
        <textarea rows={3} className={INPUT} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <input className={INPUT} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      )}
    </label>
  )
}

function ListEditor({ kind, items, onChange }) {
  const update = (i, patch) => onChange(items.map((it, j) => (j === i ? { ...it, ...patch } : it)))
  const listKey = kind === 'experience' ? 'bullets' : kind === 'projects' ? 'skills' : null
  return (
    <div className="space-y-3">
      {items.map((it, i) => (
        <div key={i} className="rounded-lg border border-border p-3 space-y-2">
          <div className="grid grid-cols-2 gap-2">
            {FIELDS[kind].map((f) => (
              <Field key={f} label={f.replace('_', ' ')} value={it[f] || ''} onChange={(v) => update(i, { [f]: v })} />
            ))}
          </div>
          {kind === 'projects' && (
            <Field label="description" multiline value={it.description || ''} onChange={(v) => update(i, { description: v })} />
          )}
          {listKey && (
            <Field
              label={listKey === 'bullets' ? 'bullets (one per line)' : 'skills (comma separated)'}
              multiline
              value={(it[listKey] || []).join(listKey === 'bullets' ? '\n' : ', ')}
              onChange={(v) => update(i, { [listKey]: v.split(listKey === 'bullets' ? '\n' : ',').map((s) => (listKey === 'bullets' ? s : s.trim())) })}
            />
          )}
          <button type="button" onClick={() => onChange(items.filter((_, j) => j !== i))}
            className="inline-flex items-center gap-1 text-xs text-text-secondary hover:text-danger">
            <Trash2 size={12} aria-hidden="true" /> Remove
          </button>
        </div>
      ))}
      <button type="button" onClick={() => onChange([...items, { ...EMPTY_ITEM[kind] }])} className={secondaryBtn}>
        <Plus size={14} aria-hidden="true" /> Add {kind === 'education' ? 'education' : kind.replace(/s$/, '')}
      </button>
    </div>
  )
}

function cleanSnapshot(s) {
  // Drop blank bullet lines / skills typed while editing.
  const clean = (arr) => (arr || []).map((x) => x.trim()).filter(Boolean)
  return {
    ...s,
    experience: (s.experience || []).map((e) => ({ ...e, bullets: clean(e.bullets) })),
    projects: (s.projects || []).map((p) => ({ ...p, skills: clean(p.skills) })),
    skills: clean(s.skills),
  }
}

function SnapshotEditor({ snapshotId, initial, onSaved }) {
  const { toast } = useToast()
  const [snap, setSnap] = useState(initial)
  const [tab, setTab] = useState('profile')
  const [saving, setSaving] = useState(false)
  const [dirty, setDirty] = useState(false)
  useEffect(() => { setSnap(initial); setDirty(false) }, [initial])

  const set = (patch) => { setSnap((s) => ({ ...s, ...patch })); setDirty(true) }
  const save = async () => {
    setSaving(true)
    try {
      const cleaned = cleanSnapshot(snap)
      await api.resumeSaveSnapshot(snapshotId, cleaned)
      setDirty(false)
      onSaved(cleaned)
      toast({ title: 'Profile snapshot saved', type: 'success' })
    } catch (e) {
      toast({ title: "Couldn't save snapshot", description: e.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }
  const TABS = [
    ['profile', 'Profile'], ['experience', `Experience (${snap.experience?.length || 0})`],
    ['education', `Education (${snap.education?.length || 0})`], ['projects', `Projects (${snap.projects?.length || 0})`],
    ['skills', `Skills (${snap.skills?.length || 0})`],
  ]

  return (
    <div className="mt-4">
      <div role="tablist" className="flex flex-wrap gap-2 mb-3">
        {TABS.map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} type="button" onClick={() => setTab(k)}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium ${tab === k ? 'bg-accent-subtle text-text-primary' : 'bg-surface-2 text-text-secondary'}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'profile' && (
        <div className="space-y-2">
          <Field label="headline" value={snap.headline || ''} onChange={(v) => set({ headline: v })} />
          <Field label="location" value={snap.location || ''} onChange={(v) => set({ location: v })} />
          <Field label="about" multiline value={snap.about || ''} onChange={(v) => set({ about: v })} />
          {snap.profile_url && <p className="text-xs text-text-secondary">Scanned profile: {snap.profile_url}</p>}
        </div>
      )}
      {['experience', 'education', 'projects'].includes(tab) && (
        <ListEditor kind={tab} items={snap[tab] || []} onChange={(v) => set({ [tab]: v })} />
      )}
      {tab === 'skills' && (
        <Field label="skills (comma separated)" multiline value={(snap.skills || []).join(', ')}
          onChange={(v) => set({ skills: v.split(',').map((s) => s.trim()) })} />
      )}
      <div className="mt-3 flex items-center gap-3">
        <button type="button" onClick={save} disabled={saving || !dirty} className={primaryBtn}>
          {saving ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Save size={14} aria-hidden="true" />}
          {saving ? 'Saving…' : 'Save edits'}
        </button>
        {dirty && <span className="text-xs text-warning">Unsaved changes — generation uses the saved snapshot.</span>}
      </div>
    </div>
  )
}

function ResultPanel({ result }) {
  const { toast } = useToast()
  const [copied, setCopied] = useState(false)
  const formRef = useRef(null)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(result.latex)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      toast({ title: 'Clipboard blocked by the browser — select the code and copy manually', type: 'error' })
    }
  }
  const download = () => {
    const blob = new Blob([result.latex], { type: 'application/x-tex' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `resume-${(result.role || 'resume').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.tex`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className={CARD} aria-labelledby="rb-result">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <h2 id="rb-result" className="text-text-primary font-semibold">Your LaTeX resume — {result.role}</h2>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={copy} className={secondaryBtn}>
            {copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />} {copied ? 'Copied' : 'Copy LaTeX'}
          </button>
          <button type="button" onClick={download} className={secondaryBtn}>
            <Download size={14} aria-hidden="true" /> Download .tex
          </button>
          {/* Overleaf's documented open-snippet API: POST form field `snip` to /docs */}
          <form ref={formRef} action="https://www.overleaf.com/docs" method="POST" target="_blank" className="inline">
            <input type="hidden" name="snip" value={result.latex} />
            <input type="hidden" name="engine" value="pdflatex" />
            <button type="submit" className={primaryBtn}>
              <ExternalLink size={14} aria-hidden="true" /> Open in Overleaf
            </button>
          </form>
        </div>
      </div>
      {result.warnings?.length > 0 && (
        <div className="mb-3 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs text-text-primary">
          <p className="flex items-center gap-1.5 font-medium mb-1"><AlertTriangle size={12} aria-hidden="true" /> Removed ungrounded content ({result.warnings.length})</p>
          <ul className="list-disc ml-5 space-y-0.5 text-text-secondary">{result.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}
      <pre className="max-h-[480px] overflow-auto rounded-lg bg-bg border border-border p-4 text-xs text-text-secondary whitespace-pre font-mono">
        <code>{result.latex}</code>
      </pre>
      <p className="text-[11px] text-text-tertiary mt-2">Review every line before sending — the AI only rephrases your scanned data, but you are the final check.</p>
    </section>
  )
}

export default function ResumeBuilder() {
  const { toast } = useToast()
  const [snapData, setSnapData] = useState(undefined) // undefined = loading, null = none
  const [loadError, setLoadError] = useState(null)
  const [scan, setScan] = useState({ status: 'idle' })
  const [scanError, setScanError] = useState(null)
  const [roles, setRoles] = useState(['Forward Deployed Engineer', 'AI/ML Engineer', 'Healthcare AI Engineer'])
  const [role, setRole] = useState('Forward Deployed Engineer')
  const [customRole, setCustomRole] = useState('')
  const [jd, setJd] = useState('')
  const [generating, setGenerating] = useState(false)
  const [genError, setGenError] = useState(null)
  const [result, setResult] = useState(null)
  const pollRef = useRef(null)

  const loadSnapshot = useCallback(() => {
    setLoadError(null)
    return api.resumeSnapshot()
      .then((r) => setSnapData(r.snapshot ? r : null))
      .catch((e) => { setLoadError(e.message || 'Request failed'); setSnapData(null) })
  }, [])

  const stopPoll = () => { if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null } }
  const pollOnce = useCallback(async () => {
    try {
      const st = await api.resumeScanStatus()
      setScan(st)
      if (st.status === 'done') {
        stopPoll()
        toast({ title: 'LinkedIn profile scanned', description: 'Review the parsed data below, then generate.', type: 'success' })
        loadSnapshot()
      } else if (st.status === 'error') {
        stopPoll()
        setScanError(st.error || 'Scan failed')
        toast({ title: 'LinkedIn scan failed', description: st.error, type: 'error' })
      }
    } catch (e) {
      stopPoll()
      setScanError(e.message)
    }
  }, [toast, loadSnapshot])
  const startPoll = useCallback(() => { stopPoll(); pollRef.current = setInterval(pollOnce, 2000) }, [pollOnce])

  useEffect(() => {
    loadSnapshot()
    api.resumeRoles().then((r) => { if (r.roles?.length) { setRoles(r.roles); setRole(r.default || r.roles[0]) } }).catch(() => {})
    // Resume polling if a scan was already running (e.g. page reload)
    api.resumeScanStatus().then((st) => { setScan(st); if (st.status === 'running') startPoll() }).catch(() => {})
    return stopPoll
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const startScan = async () => {
    setScanError(null)
    try {
      await api.resumeScan()
      setScan({ status: 'running', step: 'Starting…', progress: 0, total: 6 })
      startPoll()
    } catch (e) {
      setScanError(e.message)
      toast({ title: isBrowserError(e.message) ? 'Browser not connected' : 'Could not start scan', description: e.message, type: 'error' })
    }
  }

  const effectiveRole = role === CUSTOM ? customRole.trim() : role
  const generate = async () => {
    if (!effectiveRole) { toast({ title: 'Enter a target role', type: 'error' }); return }
    setGenerating(true)
    setGenError(null)
    try {
      const r = await api.resumeGenerate({ role: effectiveRole, jd_text: jd })
      setResult(r)
      toast({ title: 'Resume generated', description: r.warnings?.length ? `${r.warnings.length} ungrounded items removed` : undefined, type: 'success' })
    } catch (e) {
      setGenError(e.message)
      toast({ title: 'Resume generation failed', description: e.message, type: 'error' })
    } finally {
      setGenerating(false)
    }
  }

  const running = scan.status === 'running'
  const pct = running && scan.total ? Math.round(((scan.progress || 0) / scan.total) * 100) : 0

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-5">
      <div>
        <h1 className="text-2xl font-bold text-text-primary flex items-center gap-2">
          <FileCode2 size={22} className="text-text-tertiary" aria-hidden="true" /> Resume Builder
        </h1>
        <p className="text-sm text-text-secondary mt-1">
          Scan your own LinkedIn profile, check the parsed data, then generate a one-page, ATS-friendly LaTeX resume for a target role.
        </p>
      </div>

      {/* Step 1 — scan */}
      <section className={CARD} aria-labelledby="rb-step1">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 id="rb-step1" className="text-text-primary font-semibold">1. Scan LinkedIn</h2>
            <p className="text-xs text-text-secondary mt-1">
              Uses the connected browser to read your profile, experience, education, projects and skills (about 30 seconds).
              {snapData?.created_at && <> Last scan: {new Date(snapData.created_at + 'Z').toLocaleString()}.</>}
            </p>
          </div>
          <button type="button" onClick={startScan} disabled={running} className={primaryBtn}>
            {running ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <ScanSearch size={14} aria-hidden="true" />}
            {running ? 'Scanning…' : snapData ? 'Re-scan LinkedIn' : 'Scan LinkedIn'}
          </button>
        </div>

        {running && (
          <div className="mt-4" role="status" aria-live="polite">
            <div className="flex justify-between text-xs text-text-secondary mb-1"><span>{scan.step}</span><span>{pct}%</span></div>
            <div className="h-1.5 rounded bg-surface-2 overflow-hidden">
              <div className="h-full bg-text-secondary transition-all" style={{ width: `${pct}%` }} />
            </div>
          </div>
        )}

        {scanError && !running && (
          <div role="alert" className="mt-4 rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-text-primary flex flex-wrap items-center gap-3">
            <AlertTriangle size={16} className="text-danger" aria-hidden="true" />
            <span className="flex-1">
              {scanError}
              {isBrowserError(scanError) && <span className="block text-xs text-text-secondary mt-0.5">Use the browser bar at the top to start the browser and log in to LinkedIn, then retry.</span>}
            </span>
            <button type="button" onClick={startScan} className={secondaryBtn}><RefreshCw size={14} aria-hidden="true" /> Retry</button>
          </div>
        )}

        {snapData === undefined ? (
          <Skeleton rows={3} height={56} label="Loading saved profile snapshot…" className="mt-4" />
        ) : loadError ? (
          <div className="mt-4"><ErrorState title="Couldn't load your saved snapshot" description={loadError} onRetry={loadSnapshot} /></div>
        ) : snapData ? (
          <SnapshotEditor snapshotId={snapData.id} initial={snapData.snapshot}
            onSaved={(s) => setSnapData((d) => ({ ...d, snapshot: { ...s, profile_url: d.snapshot.profile_url } }))} />
        ) : !running && (
          <div className="mt-4">
            <EmptyState icon={ScanSearch} title="No LinkedIn data yet"
              description="Scan your LinkedIn profile first — the resume is built only from what's on your profile and your coolkit profile achievements." />
          </div>
        )}
      </section>

      {/* Step 2 — generate */}
      <section className={`${CARD} ${!snapData ? 'opacity-60' : ''}`} aria-labelledby="rb-step2">
        <h2 id="rb-step2" className="text-text-primary font-semibold mb-3">2. Generate resume</h2>
        <div className="grid md:grid-cols-2 gap-3">
          <label className="block">
            <span className={LABEL}>Target role</span>
            <select className={INPUT} value={role} onChange={(e) => setRole(e.target.value)} disabled={!snapData}>
              {roles.map((r) => <option key={r} value={r}>{r}</option>)}
              <option value={CUSTOM}>Custom…</option>
            </select>
          </label>
          {role === CUSTOM && (
            <Field label="Custom role" value={customRole} onChange={setCustomRole} placeholder="e.g. Solutions Engineer" />
          )}
        </div>
        <label className="block mt-3">
          <span className={LABEL}>Job description (optional)</span>
          <textarea rows={6} className={INPUT} value={jd} onChange={(e) => setJd(e.target.value)} disabled={!snapData}
            placeholder="Paste the JD to align keywords. It is never used as a source of facts about you." />
        </label>
        <div className="mt-3 flex items-center gap-3">
          <button type="button" onClick={generate} disabled={!snapData || generating || running} className={primaryBtn}>
            {generating ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />}
            {generating ? 'Writing resume…' : 'Generate resume'}
          </button>
          {!snapData && <span className="text-xs text-text-secondary">Scan LinkedIn first.</span>}
          {generating && <span className="text-xs text-text-secondary" aria-live="polite">Selecting your most relevant experience… checking every fact against your profile…</span>}
        </div>
        {genError && !generating && (
          <div className="mt-3"><ErrorState title="Couldn't generate the resume" description={`${genError} If the AI provider is down, check Settings › AI keys.`} onRetry={generate} /></div>
        )}
      </section>

      {generating && !result && <Skeleton rows={6} height={28} label="Generating LaTeX…" />}
      {result && <ResultPanel result={result} />}
    </div>
  )
}
