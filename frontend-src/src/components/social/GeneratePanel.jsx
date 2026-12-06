import { useEffect, useState } from 'react'
import { Sparkles } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Button, Card, Select, Textarea } from '../ui'

const SOURCES = [
  { id: 'study', label: 'Study note', help: 'Something you learned, in your words. Only these facts are used.' },
  { id: 'project', label: 'Project', help: 'From projects in your profile and imported LinkedIn profile.' },
  { id: 'github', label: 'GitHub repo', help: 'Public repos of the GitHub username in settings below.' },
  { id: 'manual', label: 'Free note', help: 'Any note about your work. Only these facts are used.' },
]
const KINDS = [
  { id: 'carousel', label: 'Carousel (2-7 slides)' },
  { id: 'image', label: 'Single image' },
  { id: 'reel', label: 'Reel (video slideshow)' },
]

export default function GeneratePanel({ ffmpegAvailable, onCreated }) {
  const { toast } = useToast()
  const [sourceType, setSourceType] = useState('study')
  const [kind, setKind] = useState('carousel')
  const [text, setText] = useState('')
  const [sourceRef, setSourceRef] = useState('')
  const [sources, setSources] = useState(null)
  const [sourcesErr, setSourcesErr] = useState('')
  const [busy, setBusy] = useState(false)

  const needsText = sourceType === 'study' || sourceType === 'manual'

  useEffect(() => {
    if (needsText || sources) return
    api.getSocialSources()
      .then((r) => { setSources(r); setSourcesErr('') })
      .catch((e) => setSourcesErr(e.message))
  }, [needsText, sources])

  const items = sourceType === 'project' ? sources?.projects : sourceType === 'github' ? sources?.github : null
  const help = SOURCES.find((s) => s.id === sourceType)?.help

  async function generate() {
    if (needsText && !text.trim()) { toast({ title: 'Write a note first', type: 'error' }); return }
    setBusy(true)
    try {
      const r = await api.generateSocialPost({ source_type: sourceType, kind, text, source_ref: sourceRef })
      if (r.engine === 'template') {
        toast({ title: 'Draft created from a template', description: r.fallback_reason || 'The AI engine was unavailable.', type: 'warning' })
      } else {
        toast({ title: 'Draft ready for review', description: 'Nothing is posted until you approve it.', type: 'success' })
      }
      if (r.render_error) toast({ title: 'Media could not be rendered', description: r.render_error, type: 'error' })
      if (needsText) setText('')
      setSourceRef('')
      setSources(null)  // refresh covered flags
      onCreated?.(r.post)
    } catch (e) {
      toast({ title: 'Could not create the draft', description: e.message, type: 'error' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card title="New draft">
      <div className="grid gap-4 sm:grid-cols-2">
        <Select label="Source" value={sourceType} onChange={(e) => { setSourceType(e.target.value); setSourceRef('') }} help={help}>
          {SOURCES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </Select>
        <Select label="Format" value={kind} onChange={(e) => setKind(e.target.value)}
          help={kind === 'reel' && !ffmpegAvailable ? 'ffmpeg is not installed on the server, so reels are unavailable.' : '1080×1350 images; reels are 1080×1920, 4 s per slide.'}>
          {KINDS.map((k) => <option key={k.id} value={k.id} disabled={k.id === 'reel' && !ffmpegAvailable}>{k.label}</option>)}
        </Select>
      </div>

      <div className="mt-4">
        {needsText ? (
          <Textarea label="Your note" rows={4} value={text} maxLength={4000} onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Today I learned QLoRA: fine-tune a 4-bit quantized model by training small LoRA adapters." />
        ) : sourcesErr ? (
          <p role="alert" className="text-sm text-danger">Couldn't load sources: {sourcesErr}</p>
        ) : !sources ? (
          <p className="text-sm text-text-secondary" role="status">Loading sources…</p>
        ) : (
          <>
            {sourceType === 'github' && sources.github_error && (
              <p role="alert" className="text-sm text-warning mb-2">{sources.github_error}</p>
            )}
            <Select label="Topic" value={sourceRef} onChange={(e) => setSourceRef(e.target.value)}
              help={items?.length ? 'Leave on "Next new topic" to skip topics that already have a post.' : 'No items found for this source yet.'}>
              <option value="">Next new topic</option>
              {(items || []).map((i) => (
                <option key={i.source_ref} value={i.source_ref}>{i.topic}{i.covered ? ' (already posted)' : ''}</option>
              ))}
            </Select>
          </>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between gap-3">
        <p className="text-xs text-text-tertiary">Drafts only use facts from the source. Invented numbers are rejected.</p>
        <Button variant="primary" icon={Sparkles} loading={busy} onClick={generate}
          disabled={busy || (kind === 'reel' && !ffmpegAvailable)}>
          {busy ? 'Writing draft…' : 'Generate draft'}
        </Button>
      </div>
    </Card>
  )
}
