import { useCallback, useEffect, useState } from 'react'
import { Radar } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Skeleton, ErrorState } from '../ui/States'
import { Card, SectionHeader, TextField, SelectField, SaveBar, FOCUS } from './ui'
import useDirtyForm from './useDirtyForm'

const EMPTY = { active_regions: [], default_location: '', max_jobs: 25, mode: 'semi' }

export default function SourcesSection({ onDirtyChange, onNavigate }) {
  const { toast } = useToast()
  const form = useDirtyForm(EMPTY, onDirtyChange)
  const { reset } = form
  const [regions, setRegions] = useState(null)
  const [err, setErr] = useState('')
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const v = form.value

  const load = useCallback(async () => {
    setErr('')
    try {
      const sc = await api.getSearchConfig()
      setRegions(sc.available_regions || [])
      reset({
        active_regions: sc.active_regions || [],
        default_location: sc.default_location || '',
        max_jobs: sc.max_jobs ?? 25,
        mode: sc.mode || 'semi',
      })
    } catch (e) { setErr(e.message) }
  }, [reset])
  useEffect(() => { load() }, [load])

  function validate() {
    const e = {}
    const n = Number(v.max_jobs)
    if (!Number.isInteger(n) || n < 1 || n > 500) e.max_jobs = 'Between 1 and 500'
    return e
  }

  async function save() {
    const e = validate()
    setErrors(e)
    if (Object.keys(e).length) return
    setSaving(true)
    try {
      // Backend merges keys, so only source settings are sent (career fields live in Job preferences).
      const payload = { ...v, max_jobs: Number(v.max_jobs) }
      await api.saveSearchConfig(payload)
      form.markSaved(payload)
      toast({ title: 'Source settings saved', type: 'success' })
    } catch (err2) {
      toast({ title: 'Could not save source settings', description: err2.message, type: 'error' })
    } finally { setSaving(false) }
  }

  const header = <SectionHeader title="Sources" description="Where and how coolkit looks for jobs. What to look for is set in Job preferences." />
  if (err) return <>{header}<ErrorState title="Couldn't load source settings" description={err} onRetry={load} /></>
  if (!regions) return <>{header}<Skeleton rows={4} height={56} label="Loading sources…" /></>

  return (
    <>
      {header}
      <Card title="Search scope" icon={Radar}>
        <div className="space-y-5">
          <fieldset>
            <legend className="block text-xs font-medium text-text-secondary mb-1.5">Regions to search</legend>
            {regions.length === 0 ? <p className="text-sm text-text-secondary">No regions available.</p> : (
              <div className="flex flex-wrap gap-2">
                {regions.map((r) => {
                  const on = v.active_regions.includes(r)
                  return (
                    <button key={r} type="button" aria-pressed={on}
                      onClick={() => form.set('active_regions', on ? v.active_regions.filter((x) => x !== r) : [...v.active_regions, r])}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium border capitalize ${FOCUS} ${on ? 'bg-accent-subtle border-accent text-text-primary' : 'bg-surface-2 border-border text-text-secondary hover:text-text-primary'}`}>
                      {r}
                    </button>
                  )
                })}
              </div>
            )}
          </fieldset>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            <TextField label="Default search location" value={v.default_location} onChange={(x) => form.set('default_location', x)} placeholder="City or country" help={<>Preferred locations are in <button type="button" className="text-text-primary underline hover:text-text-secondary" onClick={() => onNavigate('preferences')}>Job preferences</button>.</>} />
            <TextField label="Max jobs per run" type="number" min={1} max={500} mono value={v.max_jobs} onChange={(x) => form.set('max_jobs', x)} onBlur={() => setErrors(validate())} error={errors.max_jobs} />
            <SelectField label="Apply mode" value={v.mode} onChange={(x) => form.set('mode', x)} options={[{ value: 'semi', label: 'Review each application' }, { value: 'auto', label: 'Apply automatically' }]} />
          </div>
          <p className="text-xs text-text-secondary">Per-source toggles are on the Discover › Scraper tab.</p>
        </div>
      </Card>
      <SaveBar dirty={form.dirty} saving={saving} onSave={save} onDiscard={() => { form.discard(); setErrors({}) }} savedAt={form.savedAt} />
    </>
  )
}
