import { useEffect, useState } from 'react'
import { Wand2, Loader2, Download, FileCode2, AlertTriangle, CheckCircle2 } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import { primaryBtn, secondaryBtn } from '../components/ui/States'

const CARD = 'bg-surface border border-border rounded-xl p-5'
const INPUT = 'w-full bg-surface-2 border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder-text-tertiary focus:outline-none focus:border-accent'
const LABEL = 'block text-[11px] uppercase tracking-wide text-text-secondary mb-1'

function Segmented({ value, onChange, options, label }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-lg border border-border p-0.5 bg-surface-2">
      {options.map((o) => (
        <button key={o.id} type="button" role="radio" aria-checked={value === o.id} onClick={() => onChange(o.id)}
          className={`px-3 py-1 text-xs rounded-md ${value === o.id ? 'bg-accent text-white' : 'text-text-secondary hover:text-text-primary'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

function Chips({ items, tone }) {
  if (!items?.length) return <p className="text-xs text-text-tertiary">None</p>
  const cls = tone === 'ok' ? 'bg-success/10 text-success border-success/30' : 'bg-warning/10 text-warning border-warning/30'
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((k) => <span key={k} className={`text-[11px] px-2 py-0.5 rounded-full border ${cls}`}>{k}</span>)}
    </div>
  )
}

export default function ResumeTailor() {
  const { toast } = useToast()
  const [title, setTitle] = useState('')
  const [company, setCompany] = useState('')
  const [jd, setJd] = useState('')
  const [mode, setMode] = useState('rules')
  const [pages, setPages] = useState(1)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState(null)
  const [pdfUrl, setPdfUrl] = useState('')
  const [hasBank, setHasBank] = useState(null)
  const [settings, setSettings] = useState({ auto_tailor: false, mode: 'rules', pages: 1 })

  useEffect(() => {
    api.getResumeBank()
      .then((r) => { setHasBank(!!r.bank); if (r.settings) setSettings(r.settings) })
      .catch(() => setHasBank(false))
  }, [])
  useEffect(() => () => { if (pdfUrl) URL.revokeObjectURL(pdfUrl) }, [pdfUrl])

  async function generate() {
    if (!jd.trim() && !title.trim()) { toast({ title: 'Paste the job description first', type: 'error' }); return }
    setBusy(true)
    try {
      const r = await api.tailorResume({ jd_text: jd, title, company, mode, pages })
      setResult(r)
      setPdfUrl(await api.tailoredFileUrl(r.file))
      if (r.ai?.error) toast({ title: 'AI rewrite failed — used rules only', description: r.ai.error, type: 'warning' })
    } catch (e) {
      toast({ title: 'Could not build the resume', description: e.message, type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  async function downloadTex() {
    try {
      const url = await api.tailoredFileUrl(result.file.replace(/[^/]+$/, 'resume.tex'))
      const a = document.createElement('a'); a.href = url; a.download = 'resume.tex'; a.click()
      setTimeout(() => URL.revokeObjectURL(url), 5000)
    } catch (e) { toast({ title: 'Download failed', description: e.message, type: 'error' }) }
  }

  async function saveAuto(patch) {
    const next = { ...settings, ...patch }
    try {
      const r = await api.saveTailorSettings(next)
      setSettings(r.settings)
      toast({ title: r.settings.auto_tailor ? 'Applications will use a tailored resume' : 'Auto-tailoring off', type: 'success' })
    } catch (e) { toast({ title: 'Could not save', description: e.message, type: 'error' }) }
  }

  return (
    <div className="max-w-6xl mx-auto p-6 space-y-5">
      <header>
        <h1 className="text-xl font-semibold text-text-primary flex items-center gap-2"><Wand2 size={20} className="text-accent" /> Tailor resume</h1>
        <p className="text-sm text-text-secondary mt-1">
          Builds a resume for one job from your resume bank: picks the headline and summary, puts matching skills first,
          keeps your most relevant bullets and trims the rest to fit. It never adds skills or numbers you don't have.
        </p>
      </header>

      {hasBank === false && (
        <div role="status" className="flex items-start gap-2 text-sm text-warning bg-warning/10 border border-warning/30 rounded-lg p-3">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" /> No resume bank yet. Your resume needs to be loaded into the bank before tailoring works.
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <section className={`${CARD} space-y-4`}>
          <div className="grid grid-cols-2 gap-3">
            <label className="block"><span className={LABEL}>Job title</span>
              <input className={INPUT} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Forward Deployed Engineer" /></label>
            <label className="block"><span className={LABEL}>Company</span>
              <input className={INPUT} value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Acme AI" /></label>
          </div>
          <label className="block"><span className={LABEL}>Job description</span>
            <textarea className={`${INPUT} h-64 resize-y`} value={jd} onChange={(e) => setJd(e.target.value)} placeholder="Paste the full job description" /></label>
          <div className="flex flex-wrap items-center gap-3">
            <Segmented label="Mode" value={mode} onChange={setMode} options={[{ id: 'rules', label: 'Rules (no AI)' }, { id: 'ai', label: 'AI rewrite' }]} />
            <Segmented label="Pages" value={pages} onChange={setPages} options={[{ id: 1, label: '1 page' }, { id: 2, label: '2 pages' }]} />
            <button type="button" className={`${primaryBtn} ml-auto`} onClick={generate} disabled={busy || hasBank === false}>
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Wand2 size={14} />} {busy ? (mode === 'ai' ? 'Rewriting…' : 'Building…') : 'Build resume'}
            </button>
          </div>
          {mode === 'ai' && <p className="text-xs text-text-tertiary">AI rewrite uses your AI engine from Settings (e.g. Claude Code). Rewrites that add numbers or tools you don't have are rejected automatically.</p>}

          <div className="border-t border-border pt-4">
            <label className="flex items-center gap-2 text-sm text-text-primary">
              <input type="checkbox" checked={settings.auto_tailor} onChange={(e) => saveAuto({ auto_tailor: e.target.checked })} />
              Use a tailored resume for every auto-apply application
            </label>
            <p className="text-xs text-text-tertiary mt-1 ml-6">
              Applies to email applications and LinkedIn Easy Apply. Naukri always uses the resume on your Naukri profile.
              {settings.auto_tailor && <> Mode: <button type="button" className="underline" onClick={() => saveAuto({ mode: settings.mode === 'ai' ? 'rules' : 'ai' })}>{settings.mode === 'ai' ? 'AI rewrite' : 'rules (fast)'}</button>.</>}
            </p>
          </div>
        </section>

        <section className={`${CARD} space-y-4`}>
          {!result ? (
            <p className="text-sm text-text-tertiary">Your tailored resume will appear here.</p>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <div className="text-3xl font-semibold text-text-primary">{result.coverage}%</div>
                <div className="text-xs text-text-secondary leading-tight">of the job's keywords<br />are on this resume</div>
                <span className={`ml-auto text-xs flex items-center gap-1 ${result.fits ? 'text-success' : 'text-warning'}`}>
                  {result.fits ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />} {result.pages} page{result.pages > 1 ? 's' : ''}
                </span>
              </div>
              <div className="text-xs text-text-secondary">Headline: <span className="text-text-primary">{result.headline}</span>
                {result.bullets_dropped > 0 && <> · {result.bullets_dropped} weaker bullet{result.bullets_dropped > 1 ? 's' : ''} trimmed</>}
                {result.ai && <> · AI: {result.ai.accepted} rewrites kept, {result.ai.rejected} rejected</>}
              </div>
              <div><p className={LABEL}>Matched</p><Chips items={result.matched_keywords} tone="ok" /></div>
              <div><p className={LABEL}>Missing — learn or leave off; never added for you</p><Chips items={result.missing_keywords} tone="warn" /></div>
              <div className="flex gap-2">
                {pdfUrl && <a className={primaryBtn} href={pdfUrl} download={result.file.split('/').pop()}><Download size={14} /> Download PDF</a>}
                <button type="button" className={secondaryBtn} onClick={downloadTex}><FileCode2 size={14} /> LaTeX</button>
              </div>
              {pdfUrl && <iframe title="Tailored resume preview" src={pdfUrl} className="w-full h-[640px] rounded-lg border border-border bg-white" />}
            </>
          )}
        </section>
      </div>
    </div>
  )
}
