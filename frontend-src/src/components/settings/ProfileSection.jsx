import { useEffect, useState } from 'react'
import { User, GraduationCap, Globe2, ShieldCheck, Briefcase, Plus, X } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, SectionHeader, TextField, SelectField, SaveBar, Field, INPUT, FOCUS } from './ui'
import useDirtyForm from './useDirtyForm'
import { ResumeCard, ResumeVariantsCard } from './ResumeCards'

const EMPTY = {
  name: '', email: '', phone: '', linkedin: '', github: '', website: '',
  location: '', current_title: '', experience_years: 0, notice_period_days: 30,
  employer: '', employer_domain: '', current_salary: 0, desired_salary: 0,
  education: '', education_level: '', certifications: '',
  skills_summary: '', projects: [], achievements: [],
  require_visa: 'No', us_citizenship: 'Not Applicable', willing_to_relocate: 'Yes',
  gender: 'Decline to self-identify', ethnicity: 'Decline to self-identify',
  disability_status: "I don't wish to answer", veteran_status: 'I am not a protected veteran',
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function ProfileSection({ initial, onDirtyChange }) {
  const { toast } = useToast()
  const form = useDirtyForm({ ...EMPTY, ...(initial || {}) }, onDirtyChange)
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const p = form.value
  const { reset } = form

  useEffect(() => { if (initial) reset({ ...EMPTY, ...initial }) }, [initial, reset])

  function validate() {
    const e = {}
    if (!p.name?.trim()) e.name = 'Your name is required'
    if (p.email && !EMAIL_RE.test(p.email)) e.email = 'Enter a valid email address'
    if (Number(p.experience_years) < 0) e.experience_years = 'Must be 0 or more'
    return e
  }
  const blur = () => setErrors(validate())
  const f = (key) => ({ value: p[key], onChange: (v) => form.set(key, v) })

  async function save() {
    const e = validate()
    setErrors(e)
    if (Object.keys(e).length) { toast({ title: 'Check the highlighted fields', type: 'error' }); return }
    setSaving(true)
    try {
      const payload = {
        ...p,
        experience_years: parseInt(p.experience_years, 10) || 0,
        notice_period_days: parseInt(p.notice_period_days, 10) || 0,
        current_salary: parseInt(p.current_salary, 10) || 0,
        desired_salary: parseInt(p.desired_salary, 10) || 0,
      }
      await api.saveProfile(payload)
      form.markSaved(payload)
      toast({ title: 'Profile saved', type: 'success' })
    } catch (err) {
      toast({ title: 'Could not save profile', description: err.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const sel = (key, options, label) => <SelectField label={label} value={p[key]} onChange={(v) => form.set(key, v)} options={options} />

  return (
    <>
      <SectionHeader title="Profile" description="Your contact details and background. Used to fill application forms and sign outreach." />
      <div className="space-y-6">
        <Card title="About you" icon={User}>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <TextField label="Full name" required autoComplete="name" {...f('name')} onBlur={blur} error={errors.name} />
            <TextField label="Current or most recent title" autoComplete="organization-title" {...f('current_title')} placeholder="Your current job title" />
            <TextField label="Email" type="email" autoComplete="email" {...f('email')} onBlur={blur} error={errors.email} placeholder="you@example.com" />
            <TextField label="Phone" type="tel" autoComplete="tel" {...f('phone')} placeholder="Include country code" />
            <TextField label="Location" autoComplete="address-level2" {...f('location')} placeholder="City, Country" />
            <TextField label="Years of experience" type="number" min={0} mono {...f('experience_years')} onBlur={blur} error={errors.experience_years} />
            <TextField label="LinkedIn" autoComplete="url" {...f('linkedin')} placeholder="linkedin.com/in/your-handle" />
            <TextField label="Website or portfolio" autoComplete="url" {...f('website')} placeholder="https://" />
            <TextField label="GitHub (optional)" {...f('github')} placeholder="github.com/your-handle" />
          </div>
        </Card>

        <Card title="Current job" icon={Briefcase}>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <TextField label="Current employer" autoComplete="organization" {...f('employer')} />
            <TextField label="Employer domain" {...f('employer_domain')} placeholder="company.com" help="We never contact anyone at this domain." />
            <TextField label="Notice period (days)" type="number" min={0} mono {...f('notice_period_days')} />
            <div />
            <TextField label="Current salary" type="number" min={0} mono {...f('current_salary')} help="Only used when an application form asks." />
            <TextField label="Expected salary" type="number" min={0} mono {...f('desired_salary')} help="Same currency as in Job preferences." />
          </div>
        </Card>

        <Card title="Education and credentials" icon={GraduationCap}>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <TextField label="Education" {...f('education')} placeholder="Degree, school" />
            <SelectField
              label="Highest level"
              value={p.education_level}
              onChange={(v) => form.set('education_level', v)}
              placeholder="Select…"
              options={['High School', 'Vocational / Trade', "Associate's Degree", "Bachelor's Degree", "Master's Degree", 'Doctorate (PhD)', 'Professional Degree (MD, JD, etc.)']}
            />
            <TextField className="md:col-span-2" label="Certifications and licences" {...f('certifications')} placeholder="e.g. licences, registrations, certificates" />
            <Field label="Skills summary" className="md:col-span-2" help="A sentence or two the AI can quote in outreach.">
              {({ id, describedBy }) => (
                <textarea id={id} aria-describedby={describedBy} rows={2} value={p.skills_summary || ''} onChange={(e) => form.set('skills_summary', e.target.value)} className={`${INPUT} border-border resize-y`} />
              )}
            </Field>
            <div className="md:col-span-2">
              <p className="block text-xs font-medium text-text-secondary mb-1.5">Highlights (projects, wins, cases)</p>
              <div className="space-y-2">
                {(p.projects || []).map((proj, i) => (
                  <div key={i} className="flex gap-2">
                    <input aria-label={`Highlight ${i + 1} name`} value={proj.name || ''} placeholder="Name" className={`${INPUT} border-border w-1/3`}
                      onChange={(e) => form.set('projects', p.projects.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} />
                    <input aria-label={`Highlight ${i + 1} description`} value={proj.description || ''} placeholder="What you did and the result" className={`${INPUT} border-border flex-1`}
                      onChange={(e) => form.set('projects', p.projects.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} />
                    <button type="button" aria-label={`Remove highlight ${i + 1}`} onClick={() => form.set('projects', p.projects.filter((_, j) => j !== i))} className={`p-2 rounded text-text-secondary hover:text-danger ${FOCUS}`}>
                      <X size={14} aria-hidden="true" />
                    </button>
                  </div>
                ))}
                <button type="button" onClick={() => form.set('projects', [...(p.projects || []), { name: '', description: '' }])} className={`inline-flex items-center gap-1 text-xs text-text-primary underline hover:text-text-secondary rounded ${FOCUS}`}>
                  <Plus size={12} aria-hidden="true" /> Add highlight
                </button>
              </div>
            </div>
            <Field label="Achievements (one per line)" className="md:col-span-2">
              {({ id }) => (
                <textarea id={id} rows={3} value={(p.achievements || []).join('\n')} onChange={(e) => form.set('achievements', e.target.value.split('\n'))}
                  onBlur={() => form.set('achievements', (p.achievements || []).filter((l) => l.trim()))} className={`${INPUT} border-border resize-y`} />
              )}
            </Field>
          </div>
        </Card>

        <Card title="Work authorisation and relocation" icon={Globe2}>
          <p className="text-xs text-text-secondary mb-4">Used only to answer application-form questions.</p>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {sel('require_visa', ['No', 'Yes'], 'Need visa sponsorship')}
            {sel('us_citizenship', ['US Citizen', 'Green Card', 'H-1B', 'OPT/CPT', 'Not Applicable'], 'US work authorisation')}
            {sel('willing_to_relocate', ['Yes', 'No', 'Depends on location'], 'Willing to relocate')}
          </div>
        </Card>

        <Card title="Voluntary self-identification" icon={ShieldCheck}>
          <p className="text-xs text-text-secondary mb-4">Optional. Only used when an application form asks; "decline" is always fine.</p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {sel('gender', ['Male', 'Female', 'Non-binary', 'Decline to self-identify'], 'Gender')}
            {sel('ethnicity', ['Asian', 'Black or African American', 'Hispanic or Latino', 'White', 'Two or More Races', 'Native American', 'Pacific Islander', 'Decline to self-identify'], 'Ethnicity')}
            {sel('disability_status', ['Yes, I have a disability', 'No, I do not have a disability', "I don't wish to answer"], 'Disability status')}
            {sel('veteran_status', ['I am a protected veteran', 'I am not a protected veteran', 'Decline to self-identify'], 'Veteran status')}
          </div>
        </Card>

        <ResumeCard toast={toast} />
        <ResumeVariantsCard toast={toast} />
      </div>
      <SaveBar dirty={form.dirty} saving={saving} onSave={save} onDiscard={() => { form.discard(); setErrors({}) }} savedAt={form.savedAt} />
    </>
  )
}
