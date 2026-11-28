import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle, Check, ChevronRight, Circle, Copy, ExternalLink, FileText, Info, Plus, RefreshCw, Send,
} from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import Button, { buttonClass, FOCUS_RING } from '../components/ui/Button'
import { Textarea, Select } from '../components/ui/Input'
import Input from '../components/ui/Input'
import Badge from '../components/ui/Badge'
import { cardClass } from '../components/ui/Card'
import { Skeleton, EmptyState, ErrorState, SetupRequired } from '../components/ui/States'

const STEPS = [
  { key: 'match', label: 'Match' },
  { key: 'resume', label: 'Resume' },
  { key: 'cover', label: 'Cover letter' },
  { key: 'questions', label: 'Questions' },
  { key: 'review', label: 'Review' },
]
const TONES = ['professional', 'warm', 'concise', 'enthusiastic']
const STATUS_TONE = { met: 'success', partial: 'warning', missing: 'danger' }
const STATUS_LABEL = { met: 'Met', partial: 'Partial', missing: 'Missing' }

const H3 = 'text-[15px] leading-[22px] font-semibold text-text-primary'
const OVERLINE = 'text-[11px] font-semibold uppercase tracking-[0.06em] text-text-tertiary'

/* ── Start from a job (/studio?job=ID or ?url=…) ────────────────────────── */

function StudioStarter() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const [error, setError] = useState(null)
  const started = useRef(false)
  const job = params.get('job')
  const url = params.get('url')

  const start = useCallback(async () => {
    setError(null)
    try {
      const body = job ? { job_id: Number(job) } : {
        url, title: params.get('title') || '', company: params.get('company') || '', location: params.get('location') || '',
      }
      const r = await api.studioStart(body)
      navigate(`/studio/${r.lead_id}`, { replace: true })
    } catch (e) {
      setError(e.message || 'Could not start this application.')
    }
  }, [job, url, params, navigate])

  useEffect(() => {
    if ((job || url) && !started.current) { started.current = true; start() }
  }, [job, url, start])

  if (!job && !url) {
    return (
      <div className="p-8">
        <EmptyState icon={FileText} title="Pick a job to prepare"
          description="Open Apply Studio from a job in Discover or a card in your Pipeline."
          action={{ label: 'Go to Pipeline', to: '/pipeline' }} secondaryAction={{ label: 'Discover jobs', to: '/find' }} />
      </div>
    )
  }
  if (error) {
    return <div className="p-8"><ErrorState title="Couldn't open Apply Studio" description={error} onRetry={start}
      secondaryAction={{ label: 'Back to Pipeline', to: '/pipeline' }} /></div>
  }
  return <div className="p-8 max-w-xl"><Skeleton rows={4} label="Adding this job to your pipeline…" /></div>
}

/* ── Small pieces ───────────────────────────────────────────────────────── */

function ScoreRing({ value, label }) {
  const r = 30, c = 2 * Math.PI * r
  const v = typeof value === 'number' ? Math.max(0, Math.min(100, value)) : null
  return (
    <figure className="flex flex-col items-center gap-1">
      <svg width="76" height="76" viewBox="0 0 76 76" role="img" aria-label={`${label}: ${v ?? 'not scored'}${v !== null ? ' out of 100' : ''}`}>
        <circle cx="38" cy="38" r={r} fill="none" stroke="var(--surface-2)" strokeWidth="6" />
        {v !== null && (
          <circle cx="38" cy="38" r={r} fill="none" stroke="var(--chart-1)" strokeWidth="6" strokeLinecap="round"
            strokeDasharray={`${(v / 100) * c} ${c}`} transform="rotate(-90 38 38)" />
        )}
        <text x="38" y="43" textAnchor="middle" className="fill-[var(--text-primary)] text-[16px] font-semibold tabular-nums">
          {v ?? '–'}
        </text>
      </svg>
      <figcaption className="text-xs text-text-secondary">{label}</figcaption>
    </figure>
  )
}

function SaveIndicator({ state }) {
  const text = { saving: 'Saving…', saved: 'All changes saved', error: 'Not saved, retrying on next change', idle: '' }[state]
  return (
    <span role="status" aria-live="polite" className={`text-xs ${state === 'error' ? 'text-danger' : 'text-text-tertiary'}`}>
      {text}
    </span>
  )
}

function Stepper({ step, onStep, done }) {
  return (
    <nav aria-label="Application steps">
      <ol className="flex flex-wrap items-center gap-1">
        {STEPS.map((s, i) => {
          const active = s.key === step
          return (
            <li key={s.key} className="flex items-center gap-1">
              <button type="button" onClick={() => onStep(s.key)} aria-current={active ? 'step' : undefined}
                className={`inline-flex items-center gap-2 h-8 px-3 rounded-md text-sm font-medium ${FOCUS_RING} ${active
                  ? 'bg-accent-subtle text-text-primary shadow-[inset_2px_0_0_var(--accent)]'
                  : 'text-text-secondary hover:bg-surface-2 hover:text-text-primary'}`}>
                <span className="tabular-nums">{i + 1}</span>
                {s.label}
                {done[s.key] && <Check size={14} aria-label="done" />}
              </button>
              {i < STEPS.length - 1 && <ChevronRight size={14} aria-hidden="true" className="text-text-tertiary" />}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/* ── Left: Match panel ──────────────────────────────────────────────────── */

function MatchPanel({ match, loading, error, onRetry }) {
  if (loading) return <section className={cardClass()} aria-label="Match"><Skeleton rows={6} height={28} label="Reading the job description and scoring fit…" /></section>
  if (error) return <section className={cardClass()} aria-label="Match"><ErrorState title="Couldn't score this job" description={error} onRetry={onRetry} /></section>
  if (!match) return null
  const groups = ['missing', 'partial', 'met']
  return (
    <section className={cardClass('flex flex-col gap-4')} aria-labelledby="match-h">
      <h2 id="match-h" className={H3}>Match</h2>
      {!match.has_jd ? (
        <p className="text-sm text-text-secondary">Paste the job description in step 1 to see how you match.</p>
      ) : (
        <>
          <div className="flex justify-around">
            <ScoreRing value={match.score_before} label="Your profile" />
            <ScoreRing value={match.score_after} label={match.score_after == null ? 'Tailored (not yet)' : 'Tailored resume'} />
          </div>
          {match.score_label && <p className="text-xs text-text-secondary text-center -mt-2">{match.score_label}</p>}
          {match.role_fit === false && (
            <p className="text-xs text-text-secondary flex gap-1.5"><Info size={14} aria-hidden="true" className="shrink-0 mt-px" />
              This title is outside the target roles in your career profile.</p>
          )}
          {!match.has_snapshot && (
            <p className="text-xs text-text-secondary">
              Evidence is limited to your profile. <Link to="/resume-builder" className={`underline rounded-sm ${FOCUS_RING}`}>Scan LinkedIn</Link> for experience-level evidence.
            </p>
          )}
          <p className="text-[13px] text-text-secondary tabular-nums">
            {match.summary.met} met · {match.summary.partial} partial · {match.summary.missing} missing
          </p>
          {match.requirements.length === 0 && (
            <p className="text-sm text-text-secondary">No recognisable requirements in this job description.</p>
          )}
          <ul className="flex flex-col divide-y divide-[var(--border-subtle)]">
            {groups.flatMap((g) => match.requirements.filter((r) => r.status === g)).map((r) => (
              <li key={`${r.kind}-${r.label}`} className="py-2.5 flex flex-col gap-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium text-text-primary">{r.label}</span>
                  <Badge tone={STATUS_TONE[r.status]}>{STATUS_LABEL[r.status]}</Badge>
                </div>
                {r.note && <p className="text-xs text-text-secondary">{r.note}</p>}
                {r.evidence?.slice(0, 1).map((e, i) => (
                  <p key={i} className="text-xs text-text-tertiary">
                    <span className="font-medium text-text-secondary">{e.source} · {e.label}:</span> {e.quote}
                  </p>
                ))}
              </li>
            ))}
          </ul>
        </>
      )}
      {match.hiring_insight?.length > 0 && (
        <div className="border-t border-[var(--border-subtle)] pt-3">
          <h3 className={`${OVERLINE} mb-2`}>People you know there</h3>
          <ul className="flex flex-col gap-1.5">
            {match.hiring_insight.map((p) => (
              <li key={p.name} className="text-[13px]">
                <span className="text-text-primary font-medium">{p.name}</span>
                <span className="text-text-secondary"> · {p.detail} ({p.source})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

/* ── Right: kit ─────────────────────────────────────────────────────────── */

function KitPanel({ studio, onKit }) {
  const kit = studio.state.kit || {}
  const [portfolio, setPortfolio] = useState(kit.portfolio ?? studio.kit.find((k) => k.key === 'portfolio')?.value ?? '')
  const age = studio.posting_age_days
  return (
    <aside className={cardClass('flex flex-col gap-4')} aria-labelledby="kit-h">
      <h2 id="kit-h" className={H3}>Application kit</h2>
      <ul className="flex flex-col gap-2">
        {studio.kit.map((k) => (
          <li key={k.key} className="flex items-center gap-2 text-sm">
            {k.done
              ? <Check size={16} className="text-success shrink-0" aria-hidden="true" />
              : <Circle size={16} className="text-text-tertiary shrink-0" aria-hidden="true" />}
            <span className={k.done ? 'text-text-primary' : 'text-text-secondary'}>{k.label}</span>
            <span className="sr-only">{k.done ? 'done' : 'not done'}</span>
            {k.optional && <span className="text-xs text-text-tertiary ml-auto">Optional</span>}
          </li>
        ))}
      </ul>
      <label className="flex items-center gap-2 text-sm text-text-secondary">
        <input type="checkbox" checked={!!kit.referral_done} onChange={(e) => onKit({ referral_done: e.target.checked })}
          className="accent-[var(--accent)]" />
        I asked someone for a referral
      </label>
      <Input label="Portfolio link" type="url" placeholder="https://" value={portfolio}
        onChange={(e) => setPortfolio(e.target.value)} onBlur={() => onKit({ portfolio: portfolio.trim() })} />
      <p className="text-xs text-text-secondary flex gap-1.5">
        <Info size={14} aria-hidden="true" className="shrink-0 mt-px" />
        Nothing is sent without you. Submitting always needs your click.
      </p>
      <p className="text-xs text-text-tertiary tabular-nums">
        {age == null ? 'Posting date unknown' : age === 0 ? 'Posted today' : `Posted ${age} day${age === 1 ? '' : 's'} ago`}
        {age != null && age > 30 && ' · may be filled already'}
      </p>
    </aside>
  )
}

/* ── Center steps ───────────────────────────────────────────────────────── */

function MatchStep({ studio, persist, onReload, next }) {
  const [jd, setJd] = useState(studio.jd_text)
  const [url, setUrl] = useState(studio.apply_url)
  const dirty = jd !== studio.jd_text || url !== studio.apply_url
  const save = async () => { await persist({ jd_text: jd, apply_url: url.trim() }); onReload() }
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-text-secondary">Check the job description. The match on the left is scored against it and your own profile only.</p>
      <Textarea label="Job description" rows={14} value={jd} onChange={(e) => setJd(e.target.value)} maxLength={20000}
        help={`${jd.length.toLocaleString()} / 20,000 characters`} placeholder="Paste the full job description" />
      <Input label="Apply URL" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" />
      <div className="flex gap-2">
        <Button onClick={save} disabled={!dirty}>Save and rescore</Button>
        <Button variant="ghost" onClick={next} icon={ChevronRight}>Next: Resume</Button>
      </div>
    </div>
  )
}

function ResumeStep({ leadId, studio, onUpdated }) {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const resume = studio.state.resume
  const generate = async () => {
    setBusy(true); setErr(null)
    try {
      await api.studioResume(leadId)
      toast({ type: 'success', title: 'Resume tailored' })
      onUpdated()
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const copy = async () => {
    try { await navigator.clipboard.writeText(resume.latex); toast({ type: 'success', title: 'LaTeX copied' }) }
    catch { toast({ type: 'error', title: 'Could not copy' }) }
  }
  if (err?.code === 'no_snapshot') {
    return <SetupRequired title="Scan your LinkedIn profile first"
      description="The resume is built only from your own LinkedIn snapshot, so it needs one."
      action={{ label: 'Open Resume Builder', to: '/resume-builder' }} />
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={generate} loading={busy} icon={resume ? RefreshCw : FileText}>
          {busy ? 'Reading the job… tailoring your resume…' : resume ? 'Regenerate' : 'Tailor resume to this job'}
        </Button>
        {resume && <Button variant="ghost" icon={Copy} onClick={copy}>Copy LaTeX</Button>}
        {resume && (
          <form action="https://www.overleaf.com/docs" method="POST" target="_blank" className="inline">
            <input type="hidden" name="snip" value={resume.latex} />
            <input type="hidden" name="engine" value="pdflatex" />
            <button type="submit" className={buttonClass({ variant: 'ghost' })}>
              <ExternalLink size={16} aria-hidden="true" /> Open in Overleaf
            </button>
          </form>
        )}
      </div>
      {err && <ErrorState title="Couldn't tailor the resume" description={err.message} onRetry={generate} />}
      {!resume && !busy && !err && (
        <EmptyState icon={FileText} title="No tailored resume yet"
          description="It uses only facts from your LinkedIn snapshot and profile, emphasising what this job asks for." />
      )}
      {resume && (
        <>
          {resume.removed?.length > 0 && (
            <div className="rounded-md bg-warning-bg p-3">
              <p className="text-xs font-medium text-warning flex items-center gap-1.5 mb-1">
                <AlertTriangle size={14} aria-hidden="true" /> Removed claims we couldn't verify ({resume.removed.length})
              </p>
              <ul className="list-disc ml-5 text-xs text-text-primary">{resume.removed.map((w, i) => <li key={i}>{w}</li>)}</ul>
            </div>
          )}
          <pre tabIndex={0} aria-label="Resume LaTeX preview"
            className={`max-h-[480px] overflow-auto rounded-md bg-surface-2 p-3 text-xs font-mono text-text-primary whitespace-pre-wrap ${FOCUS_RING}`}>
            {resume.latex}
          </pre>
          <p className="text-xs text-text-tertiary">Generated {new Date(resume.generated_at).toLocaleString()}</p>
        </>
      )}
    </div>
  )
}

function RemovedClaim({ claim }) {
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(claim.text)
  const [busy, setBusy] = useState(false)
  const [added, setAdded] = useState(false)
  const add = async () => {
    setBusy(true)
    try {
      await api.studioAddEvidence(text)
      setAdded(true); setOpen(false)
      toast({ type: 'success', title: 'Added to your profile', description: 'Regenerate to use it.' })
    } catch (e) { toast({ type: 'error', title: 'Could not add', description: e.message }) } finally { setBusy(false) }
  }
  return (
    <li className="py-2 flex flex-col gap-1.5">
      <p className="text-sm text-text-primary">{claim.text}</p>
      <p className="text-xs text-text-secondary">{claim.reason}</p>
      {added ? <span className="text-xs text-text-secondary">Added to profile</span> : open ? (
        <div className="flex flex-col gap-2">
          <Input label="Achievement (only add it if it is true)" value={text} onChange={(e) => setText(e.target.value)} maxLength={500} />
          <div className="flex gap-2">
            <Button size="sm" onClick={add} loading={busy} disabled={!text.trim()}>Save to profile</Button>
            <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </div>
      ) : (
        <Button size="sm" variant="ghost" icon={Plus} className="self-start" onClick={() => setOpen(true)}>Add to profile</Button>
      )}
    </li>
  )
}

function CoverStep({ leadId, studio, onUpdated, persist }) {
  const [tone, setTone] = useState(studio.state.cover?.tone || 'professional')
  const [refine, setRefine] = useState('')
  const [busy, setBusy] = useState(null)
  const [err, setErr] = useState(null)
  const cover = studio.state.cover
  const run = async (withRefine) => {
    setBusy(withRefine ? 'refine' : 'gen'); setErr(null)
    try {
      await api.studioCoverLetter(leadId, { tone, refine: withRefine ? refine : '' })
      if (withRefine) setRefine('')
      onUpdated()
    } catch (e) { setErr(e) } finally { setBusy(null) }
  }
  const approve = async (v) => { await persist({ state: { cover: { approved: v } } }); onUpdated() }
  if (err?.code === 'no_evidence') {
    return <SetupRequired title="Add your experience first" description={err.message}
      action={{ label: 'Open Resume Builder', to: '/resume-builder' }} />
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-2">
        <Select label="Tone" value={tone} onChange={(e) => setTone(e.target.value)} wrapperClassName="w-44">
          {TONES.map((t) => <option key={t} value={t}>{t[0].toUpperCase() + t.slice(1)}</option>)}
        </Select>
        <Button onClick={() => run(false)} loading={busy === 'gen'} disabled={!!busy} icon={cover ? RefreshCw : FileText}>
          {busy === 'gen' ? 'Drafting from your profile…' : cover ? 'Regenerate' : 'Draft cover letter'}
        </Button>
      </div>
      {err && <ErrorState title="Couldn't draft the cover letter" description={err.message} onRetry={() => run(false)} />}
      {!cover && !busy && !err && (
        <EmptyState icon={FileText} title="No draft yet"
          description="The draft uses only your own evidence. Anything we can't trace back to your profile is removed and listed." />
      )}
      {cover && (
        <>
          <article className="flex flex-col gap-3" aria-label="Cover letter draft">
            {cover.paragraphs.map((p, i) => (
              <div key={i} className="flex flex-col gap-1.5">
                <p className="text-sm text-text-primary leading-6">{p.text}</p>
                <div className="flex flex-wrap gap-1" aria-label="Sources">
                  {p.sources.length === 0
                    ? <span className="inline-flex items-center h-6 px-2 rounded-md bg-surface-2 text-xs text-text-secondary">No profile source</span>
                    : p.sources.map((s) => (
                      <span key={s.id} title={s.source} className="inline-flex items-center h-6 px-2 rounded-md bg-surface-2 text-xs font-medium text-text-secondary">
                        {s.source} · {s.label}
                      </span>
                    ))}
                </div>
              </div>
            ))}
          </article>
          <p className="text-xs text-text-tertiary tabular-nums">{cover.word_count} words · {cover.tone}</p>
          {cover.removed?.length > 0 && (
            <section className="rounded-md bg-warning-bg p-3" aria-labelledby="removed-h">
              <h3 id="removed-h" className="text-xs font-medium text-warning flex items-center gap-1.5">
                <AlertTriangle size={14} aria-hidden="true" /> Removed: couldn't verify against your profile ({cover.removed.length})
              </h3>
              <ul className="divide-y divide-[var(--border-subtle)]">{cover.removed.map((c, i) => <RemovedClaim key={i} claim={c} />)}</ul>
            </section>
          )}
          <div className="flex flex-col gap-2">
            <Textarea label="Ask for changes" rows={2} value={refine} onChange={(e) => setRefine(e.target.value)}
              placeholder="e.g. shorter, mention the MedRAG project first" maxLength={1000} />
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => run(true)} loading={busy === 'refine'} disabled={!refine.trim() || !!busy}>Refine</Button>
              <Button variant={cover.approved ? 'ghost' : 'secondary'} icon={Check} aria-pressed={!!cover.approved}
                onClick={() => approve(!cover.approved)}>
                {cover.approved ? 'Approved (undo)' : 'Approve'}
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  )
}

function QuestionsStep({ leadId, studio, onUpdated }) {
  const toast = useToast()
  const [paste, setPaste] = useState('')
  const [items, setItems] = useState(studio.state.questions || [])
  const [busy, setBusy] = useState(null)
  const [err, setErr] = useState(null)
  const prefill = async () => {
    setBusy('prefill'); setErr(null)
    try { const r = await api.studioQuestions(leadId, paste); setItems(r.questions); setPaste(''); onUpdated() }
    catch (e) { setErr(e.message) } finally { setBusy(null) }
  }
  const save = async () => {
    setBusy('save')
    try {
      const r = await api.studioSaveAnswers(leadId, items)
      setItems(r.questions)
      toast({ type: 'success', title: `Saved ${r.saved} answer${r.saved === 1 ? '' : 's'}`, description: 'They will prefill future applications.' })
      onUpdated()
    } catch (e) { toast({ type: 'error', title: 'Could not save answers', description: e.message }) } finally { setBusy(null) }
  }
  const setAnswer = (i, v) => setItems((prev) => prev.map((q, j) => (j === i ? { ...q, answer: v, saved: false } : q)))
  return (
    <div className="flex flex-col gap-4">
      <Textarea label="Application questions" rows={4} value={paste} onChange={(e) => setPaste(e.target.value)}
        help="Paste one question per line. Known answers are filled from your answer bank." error={err || undefined} />
      <Button className="self-start" onClick={prefill} loading={busy === 'prefill'} disabled={!paste.trim()}>
        {items.length ? 'Replace questions' : 'Add questions'}
      </Button>
      {items.length === 0 ? (
        <EmptyState title="No questions yet" description="Skip this step if the application has no extra questions." />
      ) : (
        <>
          <ol className="flex flex-col gap-4">
            {items.map((q, i) => (
              <li key={i} className="flex flex-col gap-1">
                <Textarea label={`${i + 1}. ${q.question}`} rows={2} value={q.answer} onChange={(e) => setAnswer(i, e.target.value)} />
                <span className="text-xs text-text-tertiary">
                  {q.source === 'bank' ? 'From your answer bank' : q.answer ? (q.saved ? 'Saved' : 'Not saved yet') : 'No saved answer'}
                </span>
              </li>
            ))}
          </ol>
          <Button className="self-start" onClick={save} loading={busy === 'save'}>Save answers</Button>
        </>
      )}
    </div>
  )
}

function ReviewStep({ leadId, studio, onUpdated }) {
  const toast = useToast()
  const [confirming, setConfirming] = useState(null) // 'mark' | 'easy'
  const [busy, setBusy] = useState(false)
  const [review, setReview] = useState(null) // auto-apply status while Easy Apply runs
  const polling = useRef(null)
  const st = studio.state
  const applied = studio.studio_status === 'applied'

  useEffect(() => () => clearInterval(polling.current), [])

  const poll = () => {
    clearInterval(polling.current)
    polling.current = setInterval(async () => {
      try {
        const s = await api.getAutoApplyStatus()
        setReview(s)
        if (!s.running) { clearInterval(polling.current); setReview(null); onUpdated() }
      } catch { /* keep polling */ }
    }, 2000)
  }

  const submit = async (method) => {
    setBusy(true)
    let win = null
    if (method === 'mark_applied' && studio.apply_url) win = window.open('about:blank', '_blank') // keep popup allowed
    try {
      const r = await api.studioSubmit(leadId, method)
      setConfirming(null)
      if (method === 'easy_apply') { toast({ type: 'info', title: 'Filling the Easy Apply form', description: r.message }); poll(); return }
      if (win && r.apply_url) { win.opener = null; win.location.href = r.apply_url } else if (win) win.close()
      toast({ type: 'success', title: 'Marked as applied', description: 'Logged to your pipeline.' })
      onUpdated()
    } catch (e) {
      if (win) win.close()
      toast({ type: 'error', title: 'Not submitted', description: e.message })
    } finally { setBusy(false) }
  }
  const decide = async (d) => {
    try { await api.reviewAutoApply(d) } catch (e) { toast({ type: 'error', title: 'Could not send decision', description: e.message }) }
  }

  const q = st.questions || []
  return (
    <div className="flex flex-col gap-5">
      <dl className="grid grid-cols-[140px_1fr] gap-y-2 text-sm">
        <dt className="text-text-secondary">Resume</dt>
        <dd className="text-text-primary">{st.resume?.latex ? `Tailored for ${st.resume.role || 'this role'}` : 'Not tailored (your default resume will be used)'}</dd>
        <dt className="text-text-secondary">Cover letter</dt>
        <dd className="text-text-primary">{st.cover ? `${st.cover.word_count} words, ${st.cover.approved ? 'approved' : 'not approved'}` : 'None'}</dd>
        <dt className="text-text-secondary">Questions</dt>
        <dd className="text-text-primary tabular-nums">{q.length ? `${q.filter((x) => x.answer).length}/${q.length} answered` : 'None'}</dd>
        <dt className="text-text-secondary">Apply URL</dt>
        <dd className="text-text-primary break-all">{studio.apply_url || 'Not set'}</dd>
      </dl>
      {st.cover?.paragraphs?.length > 0 && (
        <details className="rounded-md bg-surface-2 p-3">
          <summary className={`cursor-pointer text-sm font-medium text-text-primary rounded-sm ${FOCUS_RING}`}>Cover letter text</summary>
          <div className="mt-2 flex flex-col gap-2">{st.cover.paragraphs.map((p, i) => <p key={i} className="text-sm text-text-primary">{p.text}</p>)}</div>
        </details>
      )}

      {applied ? (
        <div role="status" className="rounded-md bg-success-bg p-3 text-sm text-success flex items-center gap-2">
          <Check size={16} aria-hidden="true" /> Applied {studio.submitted_at ? `on ${new Date(studio.submitted_at + 'Z').toLocaleDateString()}` : ''}. Logged to your pipeline.
        </div>
      ) : review ? (
        <div className="rounded-md border border-border p-3 flex flex-col gap-2" role="status" aria-live="polite">
          {review.pending_review ? (
            <>
              <p className="text-sm text-text-primary">The Easy Apply form is filled and waiting for you.
                {review.pending_review.needs_attention > 0 && ` ${review.pending_review.needs_attention} answer(s) were guessed or missing; check them in the browser.`}</p>
              <div className="flex gap-2">
                <Button variant="primary" icon={Send} onClick={() => decide('submit')}>Submit application</Button>
                <Button variant="ghost" onClick={() => decide('skip')}>Don't submit</Button>
              </div>
            </>
          ) : <p className="text-sm text-text-secondary">Filling the Easy Apply form in the browser…</p>}
        </div>
      ) : confirming ? (
        <div className="rounded-md border border-border p-3 flex flex-col gap-3" role="alertdialog" aria-labelledby="confirm-h">
          <p id="confirm-h" className="text-sm text-text-primary">
            {confirming === 'easy'
              ? 'Fill the LinkedIn Easy Apply form now? You will review it and press Submit before anything is sent.'
              : 'Mark this job as applied and log it to your pipeline? The job post opens so you can apply there.'}
          </p>
          <div className="flex gap-2">
            <Button variant="primary" loading={busy} onClick={() => submit(confirming === 'easy' ? 'easy_apply' : 'mark_applied')} autoFocus>
              {confirming === 'easy' ? 'Fill form' : 'Mark as applied'}
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(null)} disabled={busy}>Cancel</Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          {studio.easy_apply && <Button variant="primary" icon={Send} onClick={() => setConfirming('easy')}>Submit with Easy Apply</Button>}
          <Button variant={studio.easy_apply ? 'secondary' : 'primary'} icon={ExternalLink} onClick={() => setConfirming('mark')}>
            Mark as applied & open job post
          </Button>
        </div>
      )}
    </div>
  )
}

/* ── Page ───────────────────────────────────────────────────────────────── */

function Studio({ leadId }) {
  const [studio, setStudio] = useState(null)
  const [loadErr, setLoadErr] = useState(null)
  const [match, setMatch] = useState(null)
  const [matchErr, setMatchErr] = useState(null)
  const [matchLoading, setMatchLoading] = useState(true)
  const [saveState, setSaveState] = useState('idle')

  const load = useCallback(async () => {
    try { setStudio(await api.studioGet(leadId)); setLoadErr(null) } catch (e) { setLoadErr(e) }
  }, [leadId])
  const loadMatch = useCallback(async () => {
    setMatchLoading(true); setMatchErr(null)
    try { setMatch(await api.studioMatch(leadId)) } catch (e) { setMatchErr(e.message) } finally { setMatchLoading(false) }
  }, [leadId])

  useEffect(() => { setStudio(null); load(); loadMatch() }, [load, loadMatch])

  const persist = useCallback(async (patch) => {
    setSaveState('saving')
    try { await api.studioSave(leadId, patch); setSaveState('saved') } catch { setSaveState('error') }
  }, [leadId])

  const setStep = (step) => { setStudio((s) => ({ ...s, step })); persist({ step }) }
  const onKit = async (kit) => { await persist({ state: { kit } }); load() }
  const refreshAll = () => { load(); loadMatch() }

  if (loadErr) {
    return <div className="p-8"><ErrorState title={loadErr.status === 404 ? 'Application not found' : "Couldn't load this application"}
      description={loadErr.status === 404 ? 'It may have been deleted, or it belongs to another account.' : loadErr.message}
      onRetry={loadErr.status === 404 ? undefined : load} secondaryAction={{ label: 'Back to Pipeline', to: '/pipeline' }} /></div>
  }
  if (!studio) {
    return <div className="p-8 flex flex-col gap-4"><Skeleton rows={2} height={32} /><Skeleton rows={6} height={44} /></div>
  }

  const { lead } = studio
  const done = {
    match: !!studio.jd_text, resume: !!studio.state.resume?.latex, cover: !!studio.state.cover?.approved,
    questions: (studio.state.questions || []).length > 0 && studio.state.questions.every((q) => q.answer),
    review: studio.studio_status === 'applied',
  }
  const idx = STEPS.findIndex((s) => s.key === studio.step)
  const next = () => setStep(STEPS[Math.min(idx + 1, STEPS.length - 1)].key)

  return (
    <div className="px-8 py-6 flex flex-col gap-5">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <div aria-hidden="true" className="w-10 h-10 rounded-md bg-surface-2 text-text-primary flex items-center justify-center font-semibold shrink-0">
            {(lead.company || '?').trim()[0]?.toUpperCase()}
          </div>
          <div className="min-w-0">
            <nav aria-label="Breadcrumb" className="text-[13px] text-text-secondary">
              <Link to="/pipeline" className={`hover:text-text-primary rounded-sm ${FOCUS_RING}`}>Pipeline</Link>
              <span aria-hidden="true"> / </span>
              <Link to={`/pipeline/${lead.id}`} className={`hover:text-text-primary rounded-sm ${FOCUS_RING}`}>{lead.company || 'Unknown company'}</Link>
              <span aria-hidden="true"> / </span><span>Apply Studio</span>
            </nav>
            <h1 className="text-2xl leading-8 font-semibold tracking-[-0.015em] text-text-primary truncate">{lead.role || 'Untitled role'}</h1>
            <SaveIndicator state={saveState} />
          </div>
        </div>
        <div className="flex items-center gap-2">
          {studio.job_url && (
            <a href={studio.job_url} target="_blank" rel="noopener noreferrer" className={buttonClass({ variant: 'secondary' })}>
              <ExternalLink size={16} aria-hidden="true" /> View job post
            </a>
          )}
          {studio.step !== 'review' && (
            <Button variant="primary" onClick={() => setStep('review')}>Review & submit</Button>
          )}
        </div>
      </header>

      <Stepper step={studio.step} onStep={setStep} done={done} />

      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)_260px] items-start">
        <MatchPanel match={match} loading={matchLoading} error={matchErr} onRetry={loadMatch} />
        <section className={cardClass()} aria-labelledby="step-h">
          <h2 id="step-h" className="text-lg leading-[26px] font-semibold text-text-primary mb-4">
            {idx + 1}. {STEPS[idx]?.label}
          </h2>
          {studio.step === 'match' && <MatchStep key={studio.updated_at} studio={studio} persist={persist} onReload={refreshAll} next={next} />}
          {studio.step === 'resume' && <ResumeStep leadId={leadId} studio={studio} onUpdated={refreshAll} />}
          {studio.step === 'cover' && <CoverStep leadId={leadId} studio={studio} onUpdated={load} persist={persist} />}
          {studio.step === 'questions' && <QuestionsStep leadId={leadId} studio={studio} onUpdated={load} />}
          {studio.step === 'review' && <ReviewStep leadId={leadId} studio={studio} onUpdated={load} />}
          {studio.step !== 'review' && studio.step !== 'match' && (
            <div className="mt-5 pt-4 border-t border-[var(--border-subtle)] flex justify-end">
              <Button variant="ghost" icon={ChevronRight} onClick={next}>Next: {STEPS[idx + 1].label}</Button>
            </div>
          )}
        </section>
        <KitPanel key={studio.updated_at} studio={studio} onKit={onKit} />
      </div>
    </div>
  )
}

export default function ApplyStudio() {
  const { leadId } = useParams()
  if (!leadId) return <StudioStarter />
  const id = Number(leadId)
  if (!Number.isInteger(id) || id <= 0) {
    return <div className="p-8"><EmptyState title="Invalid application link" action={{ label: 'Go to Pipeline', to: '/pipeline' }} /></div>
  }
  return <Studio key={id} leadId={id} />
}
