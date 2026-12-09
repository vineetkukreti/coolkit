import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Check, Upload, Loader2, FileText, Target, Mail, Compass, X, ChevronRight, Sparkles, CheckCircle2, Bot, PencilLine, Globe, ExternalLink } from 'lucide-react'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useToast } from './Toast'
import { useCapabilities } from '../lib/capabilities'
import { ChipsInput, SelectField, TextField, BTN_PRIMARY, BTN_SECONDARY, FOCUS } from './settings/ui'
import {
  EMPTY_CAREER_PROFILE, SENIORITY, REMOTE_PREFS, CURRENCIES, INDUSTRY_SUGGESTIONS,
  normalizeCareerProfile, serializeCareerProfile,
} from './settings/careerProfile'
import { AIEnginePicker } from './settings/AIEngineCard'

const dismissKey = (uid) => `coolkit_onboarding_dismissed_${uid ?? 'anon'}`

// ─── Gate: show for users whose career profile is incomplete ─────────────────

export function useOnboardingGate() {
  const { user } = useAuth()
  const uid = user?.id ?? user?.email
  const [state, setState] = useState({ show: false, checking: true, profile: null, apiMissing: false })

  useEffect(() => {
    if (!user) return
    if (localStorage.getItem(dismissKey(uid)) === 'true') { setState({ show: false, checking: false }); return }
    let cancelled = false
    api.getCareerProfile()
      .then((res) => { if (!cancelled) setState({ show: res.profile_complete === false, checking: false, profile: res.profile, apiMissing: false }) })
      .catch(async (e) => {
        if (cancelled) return
        if (e.status !== 404) { setState({ show: false, checking: false }); return }
        // Career-profile API not deployed yet: fall back to "has a name?" check.
        const p = await api.getProfile().catch(() => null)
        if (!cancelled) setState({ show: !p?.name, checking: false, profile: null, apiMissing: true })
      })
    return () => { cancelled = true }
  }, [user, uid])

  const dismiss = useCallback(() => {
    localStorage.setItem(dismissKey(uid), 'true')
    setState((s) => ({ ...s, show: false }))
  }, [uid])

  return { ...state, dismiss }
}

// ─── Progress ────────────────────────────────────────────────────────────────

const STEPS = [
  { label: 'AI', icon: Bot },
  { label: 'Resume', icon: FileText },
  { label: 'Job sites', icon: Globe },
  { label: 'Targets', icon: Target },
  { label: 'Connect', icon: Mail },
  { label: 'First jobs', icon: Compass },
]

function Progress({ current }) {
  return (
    <ol className="flex items-center gap-2 mb-8" aria-label="Setup progress">
      {STEPS.map(({ label }, i) => {
        const done = i < current
        const active = i === current
        return (
          <li key={label} className="flex-1" aria-current={active ? 'step' : undefined}>
            <div className={`h-1 rounded-full ${done || active ? 'bg-accent' : 'bg-border'}`} />
            <p className={`mt-2 text-xs flex items-center gap-1 ${active ? 'text-text-primary font-medium' : 'text-text-secondary'}`}>
              {done && <Check size={12} aria-hidden="true" className="text-text-tertiary" />}
              <span className="sr-only">Step {i + 1}: </span>{label}
            </p>
          </li>
        )
      })}
    </ol>
  )
}

// ─── Step 1: Connect your AI ────────────────────────────────────────────────

function StepAI({ onNext }) {
  const [engine, setEngine] = useState(null)
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-xl font-semibold text-text-primary">Connect your AI</h2>
        <p className="text-sm text-text-secondary mt-1">
          coolkit uses an AI to read your resume, rank jobs and draft outreach. Pick a coding assistant installed on this
          computer (it uses your existing login, no API key), or use AI APIs and add a key later in Settings.
        </p>
      </div>
      <AIEnginePicker onChange={setEngine} showInstallHelp autoPick />
      <div className="flex justify-end">
        <button type="button" className={BTN_PRIMARY} onClick={onNext} disabled={engine === null}>
          Continue <ChevronRight size={14} aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}

// ─── Basic details (filled from the resume, or by hand) ─────────────────────

const DETAIL_FIELDS = [
  { key: 'name', label: 'Full name', autoComplete: 'name' },
  { key: 'email', label: 'Email', type: 'email', autoComplete: 'email' },
  { key: 'phone', label: 'Phone', type: 'tel', autoComplete: 'tel' },
  { key: 'location', label: 'Location', autoComplete: 'address-level2' },
  { key: 'current_title', label: 'Current title', autoComplete: 'organization-title' },
  { key: 'employer', label: 'Current employer', autoComplete: 'organization' },
  { key: 'experience_years', label: 'Years of experience', type: 'number' },
  { key: 'education', label: 'Highest education' },
  { key: 'linkedin', label: 'LinkedIn URL', type: 'url' },
  { key: 'github', label: 'GitHub URL', type: 'url' },
  { key: 'website', label: 'Website', type: 'url', full: true },
]
const EMPTY_DETAILS = Object.fromEntries(DETAIL_FIELDS.map((f) => [f.key, '']))

function DetailsForm({ details, setDetails }) {
  const set = (k) => (v) => setDetails((d) => ({ ...d, [k]: v }))
  const emailErr = details.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(details.email) ? 'Enter a valid email' : null
  return (
    <fieldset className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      <legend className="text-sm font-medium text-text-primary mb-3">Your details</legend>
      {DETAIL_FIELDS.map((f) => (
        <div key={f.key} className={f.full ? 'sm:col-span-2' : ''}>
          <TextField
            label={f.label} type={f.type || 'text'} autoComplete={f.autoComplete}
            min={f.type === 'number' ? 0 : undefined}
            value={details[f.key] ?? ''} onChange={set(f.key)}
            error={f.key === 'email' ? emailErr : null}
          />
        </div>
      ))}
    </fieldset>
  )
}

// ─── Step 2: Resume ──────────────────────────────────────────────────────────

function StepResume({ onNext, onBack, onAutofill, onLeave }) {
  const { toast } = useToast()
  const fileRef = useRef(null)
  const [status, setStatus] = useState(null)
  const [uploading, setUploading] = useState(false)
  const [autofill, setAutofill] = useState('idle') // idle | running | done | heuristic | unavailable | no_ai | unreadable | failed
  const [details, setDetails] = useState(EMPTY_DETAILS)
  const [showDetails, setShowDetails] = useState(false)
  const [saving, setSaving] = useState(false)
  const savedDetails = useRef(EMPTY_DETAILS)

  useEffect(() => { api.getResumeStatus().then(setStatus).catch(() => setStatus({ exists: false })) }, [])
  useEffect(() => {
    api.getProfile().then((p) => {
      const d = { ...EMPTY_DETAILS }
      for (const k of Object.keys(d)) if (p?.[k]) d[k] = String(p[k])
      savedDetails.current = d
      setDetails((cur) => ({ ...d, ...Object.fromEntries(Object.entries(cur).filter(([, v]) => v)) }))
      if (Object.values(d).some(Boolean)) setShowDetails(true)
    }).catch(() => {})
  }, [])

  // Fill empty fields only; never overwrite what the user typed.
  const mergeDetails = (found) => setDetails((cur) => {
    const out = { ...cur }
    for (const [k, v] of Object.entries(found || {})) if (k in out && !out[k] && v !== '' && v != null) out[k] = String(v)
    return out
  })

  async function onFile(file) {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.pdf')) { toast({ title: 'Please upload a PDF', type: 'error' }); return }
    setUploading(true)
    try {
      const r = await api.uploadResume(file)
      setStatus({ exists: true, filename: r.filename || file.name })
      toast({ title: 'Resume uploaded', type: 'success' })
      runAutofill()
    } catch (e) {
      toast({ title: 'Upload failed', description: e.message, type: 'error' })
    } finally { setUploading(false) }
  }

  async function runAutofill() {
    setAutofill('running')
    try {
      const r = await api.careerProfileFromResume()
      if (r?.profile) onAutofill(normalizeCareerProfile(r.profile))
      if (r?.profile_suggestions) mergeDetails(r.profile_suggestions)
      setShowDetails(true)
      // method:"heuristic" = filled by keyword matching (no AI). Still useful, needs a closer look.
      setAutofill(r?.method === 'heuristic' ? 'heuristic' : 'done')
    } catch (e) {
      if (e.code === 'ai_not_configured') setAutofill('no_ai')
      else if (e.code === 'resume_unreadable' || e.code === 'resume_missing') setAutofill('unreadable')
      else setAutofill(e.status === 404 || e.status === 405 ? 'unavailable' : 'failed')
      setShowDetails(true)
    }
  }

  const detailsValid = !details.email || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(details.email)

  async function saveAndContinue() {
    const changed = Object.fromEntries(Object.entries(details).filter(([k, v]) => v !== savedDetails.current[k]))
    if (Object.keys(changed).length) {
      if (!detailsValid) return
      if ('experience_years' in changed) changed.experience_years = Number(changed.experience_years) || 0
      setSaving(true)
      try {
        await api.saveProfile(changed)
        savedDetails.current = { ...details }
      } catch (e) {
        toast({ title: 'Could not save your details', description: e.message, type: 'error' })
        setSaving(false)
        return
      }
      setSaving(false)
    }
    onNext()
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-xl font-semibold text-text-primary">Add your resume</h2>
        <p className="text-sm text-text-secondary mt-1">Upload it and the AI fills in your details and job targets. Or type your details in yourself.</p>
      </div>

      <div className="rounded-xl border border-dashed border-border bg-surface-2 p-6 text-center">
        {status === null ? (
          <Loader2 size={20} className="animate-spin text-text-secondary mx-auto" aria-label="Checking resume" />
        ) : status.exists ? (
          <div className="flex items-center justify-center gap-2 text-sm text-text-primary">
            <CheckCircle2 size={18} aria-hidden="true" className="text-success" /> {status.filename || 'Resume uploaded'}
          </div>
        ) : (
          <p className="text-sm text-text-secondary">PDF, up to a few MB</p>
        )}
        <input ref={fileRef} type="file" accept=".pdf,application/pdf" className="sr-only" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = '' }} />
        <button type="button" className={`${status?.exists ? BTN_SECONDARY : BTN_PRIMARY} mt-4`} disabled={uploading} onClick={() => fileRef.current?.click()}>
          {uploading ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Upload size={14} aria-hidden="true" />}
          {status?.exists ? 'Replace resume' : 'Upload resume'}
        </button>
      </div>

      {status?.exists && (
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className={BTN_SECONDARY} onClick={runAutofill} disabled={autofill === 'running' || autofill === 'done' || autofill === 'heuristic'}>
            {autofill === 'running' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />}
            {autofill === 'running' ? 'Reading your resume…' : 'Read my resume again'}
          </button>
          <span role="status" className="text-xs text-text-secondary">
            {autofill === 'running' && 'This can take up to a minute with a coding assistant.'}
            {autofill === 'done' && 'Done. Check your details below; your job targets are on the next step.'}
            {autofill === 'heuristic' && 'Filled in without AI, from patterns in your resume. Please check everything below.'}
            {autofill === 'unavailable' && 'Autofill isn\'t available yet. You can fill targets in by hand.'}
            {autofill === 'no_ai' && <>Reading the resume needs an AI. Go back a step to pick one, or <Link to="/settings?section=ai" onClick={onLeave} className="underline underline-offset-2 text-text-primary">add a key in Settings</Link>. You can fill your details in by hand.</>}
            {autofill === 'unreadable' && <>We couldn't read text from this PDF (it may be a scanned image). Try a text-based PDF, or fill targets in by hand. <Link to="/settings?section=profile" onClick={onLeave} className="underline underline-offset-2 text-text-primary">Manage resume in Settings</Link></>}
            {autofill === 'failed' && 'Couldn\'t read the resume. You can fill targets in by hand.'}
          </span>
        </div>
      )}

      {showDetails ? (
        <DetailsForm details={details} setDetails={setDetails} />
      ) : (
        <button type="button" className={`${BTN_SECONDARY} self-start`} onClick={() => setShowDetails(true)}>
          <PencilLine size={14} aria-hidden="true" /> Fill in my details by hand
        </button>
      )}

      <div className="flex justify-between items-center gap-2">
        <button type="button" className={BTN_SECONDARY} onClick={onBack}>Back</button>
        <button type="button" className={BTN_PRIMARY} onClick={saveAndContinue}
          disabled={status === null || uploading || saving || autofill === 'running' || !detailsValid}>
          {saving && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
          {status?.exists || Object.values(details).some(Boolean) ? 'Save and continue' : 'Skip for now'} <ChevronRight size={14} aria-hidden="true" />
        </button>
      </div>
      {!status?.exists && status !== null && (
        <p className="text-xs text-text-secondary text-right -mt-4">You can upload it later in Settings › Profile. Applying needs a resume.</p>
      )}
    </div>
  )
}

// ─── Step 3: Job sites (LinkedIn, Naukri) ───────────────────────────────────

const SITE_HINT = {
  linkedin: 'Finds jobs and posts, and messages recruiters.',
  naukri: 'Finds jobs and applies with your Naukri profile.',
}

function StepSites({ onNext, onBack }) {
  const { toast } = useToast()
  const [sites, setSites] = useState(null)
  const [blocked, setBlocked] = useState(false)
  const [opening, setOpening] = useState(null)
  const [waiting, setWaiting] = useState(false)

  const refresh = useCallback(() => api.getJobSites()
    .then((r) => setSites(r.sites))
    .catch((e) => { if (e.status === 403) setBlocked(true); setSites({}) }), [])

  useEffect(() => { refresh() }, [refresh])
  // While a login window is open, re-check every few seconds so the tick appears by itself.
  useEffect(() => {
    if (!waiting) return
    const t = setInterval(refresh, 4000)
    return () => clearInterval(t)
  }, [waiting, refresh])
  useEffect(() => {
    if (waiting && sites && Object.values(sites).every((x) => x.logged_in)) setWaiting(false)
  }, [waiting, sites])

  async function login(site) {
    setOpening(site)
    try {
      await api.openJobSiteLogin(site)
      setWaiting(true)
      toast({ title: `Log in to ${sites?.[site]?.label || site} in the window that opened`, description: 'This page updates when you\'re in.', type: 'success' })
    } catch (e) {
      toast({ title: 'Could not open the login page', description: e.message, type: 'error' })
    } finally { setOpening(null) }
  }

  const entries = Object.entries(sites || {})
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-xl font-semibold text-text-primary">Log in to job sites</h2>
        <p className="text-sm text-text-secondary mt-1">
          coolkit searches and applies through its own browser window. Log in there once; it stays logged in.
          Your password goes only to the site, never to coolkit.
        </p>
      </div>
      {blocked ? (
        <p role="status" className="text-sm text-warning">Job-site logins are only available to this computer's owner account.</p>
      ) : sites === null ? (
        <Loader2 size={20} className="animate-spin text-text-secondary" aria-label="Checking logins" />
      ) : (
        <ul className="flex flex-col gap-3">
          {entries.map(([key, s]) => (
            <li key={key} className="p-4 rounded-xl bg-surface-2 border border-border flex items-center gap-3">
              {s.logged_in
                ? <CheckCircle2 size={18} aria-hidden="true" className="text-success shrink-0" />
                : <Globe size={18} aria-hidden="true" className="text-text-secondary shrink-0" />}
              <div className="flex-1 min-w-0">
                <p className="text-sm font-medium text-text-primary">{s.label}{s.logged_in && <span className="ml-2 text-xs font-normal text-success">Logged in</span>}</p>
                <p className="text-xs text-text-tertiary">{SITE_HINT[key]}</p>
              </div>
              {!s.logged_in && (
                <button type="button" className={BTN_SECONDARY} onClick={() => login(key)} disabled={opening !== null}>
                  {opening === key ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <ExternalLink size={14} aria-hidden="true" />}
                  {opening === key ? 'Opening…' : 'Log in'}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {waiting && (
        <p role="status" className="text-xs text-text-secondary flex items-center gap-2">
          <Loader2 size={12} className="animate-spin" aria-hidden="true" /> Waiting for you to finish logging in…
        </p>
      )}
      <div className="flex justify-between">
        <button type="button" className={BTN_SECONDARY} onClick={onBack}>Back</button>
        <button type="button" className={BTN_PRIMARY} onClick={onNext}>
          {entries.length && entries.every(([, s]) => s.logged_in) ? 'Continue' : 'Skip for now'} <ChevronRight size={14} aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}

// ─── Step 4: Targets ─────────────────────────────────────────────────────────

function StepTargets({ profile, setProfile, apiMissing, onNext, onBack }) {
  const { toast } = useToast()
  const [saving, setSaving] = useState(false)
  const set = (k) => (v) => setProfile((p) => ({ ...p, [k]: v }))
  const p = profile
  const salaryErr = p.min_salary !== '' && p.min_salary !== null && Number(p.min_salary) < 0 ? 'Enter a positive number' : null
  const currencyErr = p.min_salary && !p.salary_currency ? 'Pick a currency' : null

  async function save() {
    if (salaryErr || currencyErr) return
    if (apiMissing) { onNext(); return }
    setSaving(true)
    try {
      await api.saveCareerProfile(serializeCareerProfile(p))
      onNext()
    } catch (e) {
      toast({ title: 'Could not save your targets', description: e.message, type: 'error' })
    } finally { setSaving(false) }
  }

  return (
    <div className="flex flex-col gap-5">
      <div>
        <h2 className="text-xl font-semibold text-text-primary">What are you looking for?</h2>
        <p className="text-sm text-text-secondary mt-1">We rank every job against this. You can change it any time in Settings › Job preferences.</p>
      </div>
      {apiMissing && (
        <p role="status" className="text-xs text-warning">This server can't store job preferences yet, so these answers won't be saved. You can skip this step.</p>
      )}
      <ChipsInput label="Target roles" value={p.target_roles} onChange={set('target_roles')} placeholder="e.g. Recruiter, Sales Engineer, ICU Nurse" />
      <ChipsInput label="Industries" value={p.domains} onChange={set('domains')} suggestions={INDUSTRY_SUGGESTIONS} placeholder="Any you prefer (optional)" />
      <ChipsInput label="Locations" value={p.locations} onChange={set('locations')} placeholder="Cities, regions or countries" />
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <SelectField label="Seniority" value={p.seniority} onChange={set('seniority')} options={SENIORITY} placeholder="Select…" />
        <SelectField label="Work mode" value={p.remote_pref} onChange={set('remote_pref')} options={REMOTE_PREFS} placeholder="Select…" />
        <TextField label="Minimum salary (yearly)" type="number" min={0} mono value={p.min_salary} onChange={set('min_salary')} error={salaryErr} />
        <SelectField label="Currency" value={p.salary_currency} onChange={set('salary_currency')} options={CURRENCIES} placeholder="—" error={currencyErr} />
      </div>
      <div className="flex justify-between gap-3">
        <button type="button" className={BTN_SECONDARY} onClick={onBack}>Back</button>
        <div className="flex gap-2">
          <button type="button" className={BTN_SECONDARY} onClick={onNext}>Skip</button>
          <button type="button" className={BTN_PRIMARY} onClick={save} disabled={saving || !p.target_roles.length}>
            {saving && <Loader2 size={14} className="animate-spin" aria-hidden="true" />} Save and continue
          </button>
        </div>
      </div>
    </div>
  )
}

// ─── Step 5: Connect mailbox (optional) ──────────────────────────────────────

function StepConnect({ onNext, onSkip, onBack, onOpenSettings }) {
  const [configured, setConfigured] = useState(null)
  useEffect(() => { api.getAllSettings().then((s) => setConfigured(!!s?.smtp?.smtp_password_set)).catch(() => setConfigured(false)) }, [])

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h2 className="text-xl font-semibold text-text-primary">Connect your mailbox</h2>
        <p className="text-sm text-text-secondary mt-1">Optional. Lets you send outreach and track replies from your own address. Nothing is ever sent without your review.</p>
      </div>
      <div className="p-4 rounded-xl bg-surface-2 border border-border flex items-center gap-3">
        {configured === null ? <Loader2 size={16} className="animate-spin text-text-secondary" aria-label="Checking mailbox" />
          : configured ? <CheckCircle2 size={18} aria-hidden="true" className="text-success" />
            : <Mail size={18} aria-hidden="true" className="text-text-secondary" />}
        <p className="flex-1 text-sm text-text-primary">{configured ? 'Mailbox connected' : 'No mailbox connected'}</p>
        {!configured && configured !== null && (
          <button type="button" className={BTN_SECONDARY} onClick={onOpenSettings}>Set up in Settings</button>
        )}
      </div>
      <div className="flex justify-between">
        <button type="button" className={BTN_SECONDARY} onClick={onBack}>Back</button>
        <button type="button" className={BTN_PRIMARY} onClick={configured ? onNext : onSkip}>
          {configured ? 'Continue' : 'Skip for now'} <ChevronRight size={14} aria-hidden="true" />
        </button>
      </div>
    </div>
  )
}

// ─── Step 6: First jobs ──────────────────────────────────────────────────────

function StepFirstJobs({ profile, onFinish, onBack }) {
  const roles = profile.target_roles || []
  const locs = profile.locations || []
  const label = roles.length
    ? `Find ${roles[0]} jobs${locs.length ? ` in ${locs[0]}` : ''}`
    : 'Find my first jobs'
  return (
    <div className="flex flex-col gap-6 text-center items-center">
      <CheckCircle2 size={44} aria-hidden="true" className="text-success" />
      <div>
        <h2 className="text-xl font-semibold text-text-primary">You're ready to find jobs</h2>
        <p className="text-sm text-text-secondary mt-1 max-w-md">
          {roles.length
            ? `We'll search for ${roles.slice(0, 3).join(', ')}${roles.length > 3 ? ` and ${roles.length - 3} more` : ''} and rank results against your profile.`
            : 'Head to Discover to run your first search. Add target roles in Settings › Job preferences for better matches.'}
        </p>
      </div>
      <div className="flex gap-2 flex-wrap justify-center">
        <button type="button" className={BTN_SECONDARY} onClick={onBack}>Back</button>
        <button type="button" className={BTN_PRIMARY} onClick={onFinish}>
          <Compass size={14} aria-hidden="true" /> {label}
        </button>
      </div>
    </div>
  )
}

// ─── Wizard ──────────────────────────────────────────────────────────────────

export default function Onboarding({ initialProfile, apiMissing, onClose }) {
  const navigate = useNavigate()
  const { refresh: refreshCaps } = useCapabilities()
  const [step, setStep] = useState(0)
  const [profile, setProfile] = useState(() => normalizeCareerProfile(initialProfile || EMPTY_CAREER_PROFILE))
  const dialogRef = useRef(null)

  const next = () => setStep((s) => Math.min(s + 1, STEPS.length - 1))
  const back = () => setStep((s) => Math.max(s - 1, 0))

  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    dialogRef.current?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // Close the wizard and land on a populated Discover screen (search auto-runs).
  const finish = () => {
    const roles = profile.target_roles || []
    const locs = profile.locations || []
    const qs = new URLSearchParams()
    // One role + one location per search: the button promises exactly this search.
    if (roles.length) { qs.set('q', roles[0]); qs.set('auto', '1') }
    if (locs.length) qs.set('loc', locs[0])
    onClose()
    refreshCaps()
    navigate(`/find${qs.toString() ? `?${qs}` : ''}`)
  }

  // Merge autofilled values without overwriting anything the user already typed.
  const applyAutofill = (draft) => setProfile((cur) => {
    const out = { ...cur }
    for (const [k, v] of Object.entries(draft)) {
      const empty = Array.isArray(cur[k]) ? !cur[k].length : k === 'skills' ? !Object.keys(cur[k] || {}).length : !cur[k]
      if (empty) out[k] = v
    }
    return out
  })

  return (
    <div className="fixed inset-0 z-[9000] flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="onboarding-title"
        className="relative w-full max-w-xl bg-surface border border-border rounded-2xl shadow-2xl shadow-black/60 p-8 max-h-[90vh] overflow-y-auto focus:outline-none"
      >
        <div className="flex items-center justify-between mb-6">
          <p id="onboarding-title" className="text-sm font-medium text-text-primary">Set up coolkit</p>
          <button type="button" onClick={onClose} className={`inline-flex items-center gap-1 text-xs text-text-secondary hover:text-text-primary rounded px-2 py-1 ${FOCUS}`}>
            Skip setup <X size={14} aria-hidden="true" />
          </button>
        </div>
        <Progress current={step} />
        {step === 0 && <StepAI onNext={next} />}
        {step === 1 && <StepResume onNext={next} onBack={back} onAutofill={applyAutofill} onLeave={onClose} />}
        {step === 2 && <StepSites onNext={next} onBack={back} />}
        {step === 3 && <StepTargets profile={profile} setProfile={setProfile} apiMissing={apiMissing} onNext={next} onBack={back} />}
        {step === 4 && <StepConnect onNext={next} onSkip={() => setStep(5)} onBack={back} onOpenSettings={() => { onClose(); navigate('/settings?section=email') }} />}
        {step === 5 && <StepFirstJobs profile={profile} onBack={back} onFinish={finish} />}
      </div>
    </div>
  )
}
