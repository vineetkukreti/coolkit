import { useCallback, useEffect, useState } from 'react'
import { Target, Sparkles, X, Plus, Info } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Skeleton, ErrorState, SetupRequired } from '../ui/States'
import {
  Card, SectionHeader, TextField, SelectField, ChipsInput, SaveBar, INPUT, BTN_SECONDARY, FOCUS,
} from './ui'
import useDirtyForm from './useDirtyForm'
import {
  EMPTY_CAREER_PROFILE, SENIORITY, REMOTE_PREFS, JOB_TYPES, CURRENCIES, INDUSTRY_SUGGESTIONS,
  normalizeCareerProfile, serializeCareerProfile, localMissing, MISSING_LABELS,
} from './careerProfile'

function SkillsEditor({ value, onChange }) {
  const [name, setName] = useState('')
  const [weight, setWeight] = useState(3)
  const entries = Object.entries(value || {})

  function add() {
    const n = name.trim()
    if (!n) return
    onChange({ ...value, [n]: Number(weight) })
    setName('')
  }

  return (
    <div>
      <p className="block text-xs font-medium text-text-secondary mb-1.5" id="skills-label">Skills and weight</p>
      <p className="text-xs text-text-secondary mb-2">Weight 1 (nice to have) to 5 (core strength). Used to rank jobs for you.</p>
      {entries.length > 0 && (
        <ul aria-labelledby="skills-label" className="flex flex-col gap-1.5 mb-3">
          {entries.map(([skill, w]) => (
            <li key={skill} className="flex items-center gap-3 px-3 py-1.5 rounded-lg bg-surface-2 border border-border">
              <span className="flex-1 text-sm text-text-primary truncate">{skill}</span>
              <label className="sr-only" htmlFor={`w-${skill}`}>Weight for {skill}</label>
              <input
                id={`w-${skill}`}
                type="range" min="1" max="5" step="1" value={w}
                onChange={(e) => onChange({ ...value, [skill]: Number(e.target.value) })}
                className="w-28 accent-accent"
              />
              <span className="w-4 text-center font-mono text-xs text-text-primary" aria-hidden="true">{w}</span>
              <button
                type="button"
                aria-label={`Remove ${skill}`}
                onClick={() => { const n = { ...value }; delete n[skill]; onChange(n) }}
                className={`p-1 rounded text-text-secondary hover:text-danger ${FOCUS}`}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2">
        <label htmlFor="new-skill" className="sr-only">New skill</label>
        <input
          id="new-skill"
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } }}
          placeholder="Add a skill, e.g. negotiation, patient care, SQL"
          className={`${INPUT} border-border flex-1`}
        />
        <label htmlFor="new-skill-weight" className="sr-only">Weight</label>
        <select id="new-skill-weight" value={weight} onChange={(e) => setWeight(e.target.value)} className={`${INPUT} border-border w-20`}>
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <button type="button" onClick={add} disabled={!name.trim()} className={BTN_SECONDARY}>
          <Plus size={14} aria-hidden="true" /> Add
        </button>
      </div>
    </div>
  )
}

function JobTypesPicker({ value, onChange }) {
  return (
    <fieldset>
      <legend className="block text-xs font-medium text-text-secondary mb-1.5">Job types</legend>
      <div className="flex flex-wrap gap-2">
        {JOB_TYPES.map((t) => {
          const on = value.includes(t.value)
          return (
            <button
              key={t.value}
              type="button"
              aria-pressed={on}
              onClick={() => onChange(on ? value.filter((x) => x !== t.value) : [...value, t.value])}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border ${FOCUS} ${on ? 'bg-accent-subtle border-accent text-text-primary' : 'bg-surface-2 border-border text-text-secondary hover:text-text-primary'}`}
            >
              {t.label}
            </button>
          )
        })}
      </div>
    </fieldset>
  )
}

export function CompletenessBanner({ missing }) {
  if (!missing?.length) return null
  return (
    <div role="status" className="mb-6 flex items-start gap-3 p-4 rounded-xl bg-info-bg border border-info/30">
      <Sparkles size={18} aria-hidden="true" className="text-info shrink-0 mt-0.5" />
      <div>
        <p className="text-sm font-medium text-text-primary">Finish your profile so we can rank jobs for you</p>
        <p className="text-xs text-text-secondary mt-0.5">Still missing: {missing.map((m) => MISSING_LABELS[m] || m.replace(/_/g, ' ')).join(', ')}</p>
      </div>
    </div>
  )
}

export default function JobPreferencesSection({ onDirtyChange }) {
  const { toast } = useToast()
  const [state, setState] = useState('loading') // loading | ready | missing | error
  const [error, setError] = useState('')
  const [serverMissing, setServerMissing] = useState(null)
  const [saving, setSaving] = useState(false)
  const [errors, setErrors] = useState({})
  const form = useDirtyForm(EMPTY_CAREER_PROFILE, onDirtyChange)
  const p = form.value

  const load = useCallback(async () => {
    setState('loading')
    try {
      const res = await api.getCareerProfile()
      form.reset(normalizeCareerProfile(res.profile))
      setServerMissing(Array.isArray(res.missing) ? res.missing : null)
      setState('ready')
    } catch (e) {
      if (e.status === 404) setState('missing')
      else { setError(e.message); setState('error') }
    }
  }, [form.reset]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load() }, [load])

  function validate(v = p) {
    const e = {}
    const y = v.years_experience
    if (y !== '' && y !== null && (Number.isNaN(Number(y)) || Number(y) < 0 || Number(y) > 60)) e.years_experience = 'Enter a number between 0 and 60'
    const s = v.min_salary
    if (s !== '' && s !== null && (Number.isNaN(Number(s)) || Number(s) < 0)) e.min_salary = 'Enter a positive number'
    if (s !== '' && s !== null && !v.salary_currency) e.salary_currency = 'Pick a currency for your salary'
    return e
  }
  const blur = () => setErrors(validate())

  async function save() {
    const e = validate()
    setErrors(e)
    if (Object.keys(e).length) { toast({ title: 'Check the highlighted fields', type: 'error' }); return }
    setSaving(true)
    try {
      const res = await api.saveCareerProfile(serializeCareerProfile(p))
      form.markSaved(res?.profile ? normalizeCareerProfile(res.profile) : p)
      if (Array.isArray(res?.missing)) setServerMissing(res.missing)
      else setServerMissing(null)
      toast({ title: 'Job preferences saved', description: 'Jobs will be ranked with your updated preferences.', type: 'success' })
    } catch (err) {
      toast({ title: 'Could not save job preferences', description: err.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const header = <SectionHeader title="Job preferences" description="What you're looking for. Used to search, filter and rank jobs, and to personalise outreach." />

  if (state === 'loading') return <>{header}<Skeleton rows={6} height={56} label="Loading job preferences…" /></>
  if (state === 'missing') {
    return (
      <>
        {header}
        <SetupRequired
          title="Job preferences aren't available yet"
          description="This server doesn't support saving career preferences yet. Update coolkit, then try again."
          action={{ label: 'Check again', onClick: load }}
        />
      </>
    )
  }
  if (state === 'error') return <>{header}<ErrorState title="Couldn't load your job preferences" description={error} onRetry={load} /></>

  const missing = form.dirty || serverMissing === null ? localMissing(p) : serverMissing

  return (
    <>
      {header}
      <CompletenessBanner missing={missing} />
      <div className="space-y-6">
        <Card title="What you want" icon={Target}>
          <div className="space-y-5">
            <TextField
              label="Headline"
              value={p.headline}
              onChange={(v) => form.set('headline', v)}
              placeholder="One line about you, e.g. Bilingual account manager with 6 years in B2B sales"
              help="Shown to the AI when it writes outreach and scores fit."
            />
            <ChipsInput label="Target roles" value={p.target_roles} onChange={(v) => form.set('target_roles', v)} placeholder="e.g. Account Executive, Staff Nurse, HR Business Partner" />
            <ChipsInput label="Industries / domains" value={p.domains} onChange={(v) => form.set('domains', v)} suggestions={INDUSTRY_SUGGESTIONS} placeholder="Industries you want to work in" />
            <ChipsInput
              label="Keywords"
              value={p.domain_keywords}
              onChange={(v) => form.set('domain_keywords', v)}
              lowercase
              placeholder="Words that signal a good match"
              help="Jobs mentioning these get a relevance boost."
            />
            <SkillsEditor value={p.skills} onChange={(v) => form.set('skills', v)} />
          </div>
        </Card>

        <Card title="Level and conditions" icon={Info}>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <SelectField label="Seniority" value={p.seniority} onChange={(v) => form.set('seniority', v)} options={SENIORITY} placeholder="Select…" />
            <TextField
              label="Years of experience"
              type="number" min={0} max={60}
              value={p.years_experience}
              onChange={(v) => form.set('years_experience', v)}
              onBlur={blur}
              error={errors.years_experience}
              mono
            />
            <SelectField label="Work mode" value={p.remote_pref} onChange={(v) => form.set('remote_pref', v)} options={REMOTE_PREFS} placeholder="Select…" />
            <div className="grid grid-cols-[1fr_110px] gap-2">
              <TextField
                label="Minimum salary (yearly)"
                type="number" min={0}
                value={p.min_salary}
                onChange={(v) => form.set('min_salary', v)}
                onBlur={blur}
                error={errors.min_salary}
                mono
              />
              <SelectField label="Currency" value={p.salary_currency} onChange={(v) => { form.set('salary_currency', v); setErrors((e) => ({ ...e, salary_currency: undefined })) }} options={CURRENCIES} placeholder="—" error={errors.salary_currency} />
            </div>
            <div className="md:col-span-2">
              <ChipsInput label="Locations" value={p.locations} onChange={(v) => form.set('locations', v)} placeholder="Cities, regions or countries" />
            </div>
            <div className="md:col-span-2">
              <JobTypesPicker value={p.job_types} onChange={(v) => form.set('job_types', v)} />
            </div>
            <div className="md:col-span-2">
              <ChipsInput label="Languages" value={p.languages} onChange={(v) => form.set('languages', v)} placeholder="Languages you work in" />
            </div>
            <div className="md:col-span-2">
              <ChipsInput label="Excluded companies" value={p.excluded_companies} onChange={(v) => form.set('excluded_companies', v)} placeholder="Never show or contact these companies" help="Add your current employer here to keep your search private." />
            </div>
          </div>
        </Card>
      </div>
      <SaveBar dirty={form.dirty} saving={saving} onSave={save} onDiscard={() => { form.discard(); setErrors({}) }} savedAt={form.savedAt} />
    </>
  )
}
