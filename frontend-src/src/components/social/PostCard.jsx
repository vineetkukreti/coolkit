import { useEffect, useState } from 'react'
import { ChevronLeft, ChevronRight, Send, CalendarClock, X, Trash2, Pencil, ExternalLink, Loader2 } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Badge, Button, Card, Input, Textarea } from '../ui'

export const STATUS = {
  draft: { tone: 'neutral', label: 'Draft' },
  approved: { tone: 'info', label: 'Publishing…' },
  scheduled: { tone: 'interview', label: 'Scheduled' },
  published: { tone: 'success', label: 'Published' },
  failed: { tone: 'danger', label: 'Failed' },
  rejected: { tone: 'neutral', label: 'Rejected' },
}
const KIND_LABEL = { image: 'Image', carousel: 'Carousel', reel: 'Reel' }
const SOURCE_LABEL = { project: 'Project', study: 'Study', github: 'GitHub', manual: 'Note' }

function MediaPreview({ post }) {
  const [urls, setUrls] = useState({})
  const [idx, setIdx] = useState(0)
  const [err, setErr] = useState('')
  const isReel = post.kind === 'reel'
  const names = isReel ? post.media_paths.filter((n) => n.endsWith('.mp4')) : post.media_paths
  const key = `${post.id}:${post.updated_at}`

  useEffect(() => {
    let alive = true
    const made = []
    setErr(''); setIdx(0); setUrls({})
    Promise.all(names.map((n) => api.socialMediaUrl(post.id, n).then((u) => { made.push(u); return [n, u] })))
      .then((pairs) => { if (alive) setUrls(Object.fromEntries(pairs)) })
      .catch((e) => alive && setErr(e.message))
    return () => { alive = false; made.forEach((u) => URL.revokeObjectURL(u)) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  const aspect = isReel ? 'aspect-[9/16]' : 'aspect-[4/5]'
  if (!names.length) {
    return <div className={`${aspect} w-full rounded-md bg-surface-2 flex items-center justify-center text-xs text-text-secondary p-4 text-center`}>
      {post.error || 'No media rendered yet'}
    </div>
  }
  if (err) return <div className={`${aspect} w-full rounded-md bg-surface-2 flex items-center justify-center text-xs text-danger`}>{err}</div>
  const src = urls[names[idx]]
  return (
    <div className={`relative ${aspect} w-full rounded-md bg-surface-2 overflow-hidden`}>
      {!src ? (
        <div className="absolute inset-0 motion-safe:animate-pulse" role="status"><span className="sr-only">Loading preview…</span></div>
      ) : isReel ? (
        <video src={src} controls muted playsInline className="w-full h-full object-cover" aria-label="Reel preview" />
      ) : (
        <img src={src} alt={post.slides[idx] || `Slide ${idx + 1}`} className="w-full h-full object-cover" />
      )}
      {names.length > 1 && (
        <>
          <Button size="sm" aria-label="Previous slide" icon={ChevronLeft} className="absolute left-2 top-1/2 -translate-y-1/2"
            disabled={idx === 0} onClick={() => setIdx((i) => i - 1)} />
          <Button size="sm" aria-label="Next slide" icon={ChevronRight} className="absolute right-2 top-1/2 -translate-y-1/2"
            disabled={idx === names.length - 1} onClick={() => setIdx((i) => i + 1)} />
          <span className="absolute bottom-2 right-2 text-xs font-mono tabular-nums bg-surface px-1.5 rounded-sm text-text-secondary">{idx + 1}/{names.length}</span>
        </>
      )}
    </div>
  )
}

function Editor({ post, onSaved, onCancel }) {
  const { toast } = useToast()
  const [caption, setCaption] = useState(post.caption || '')
  const [hashtags, setHashtags] = useState((post.hashtags || []).join(' '))
  const [slides, setSlides] = useState((post.slides || []).join('\n---\n'))
  const [saving, setSaving] = useState(false)
  const slideList = slides.split(/\n-{3,}\n/).map((s) => s.trim()).filter(Boolean)
  const origSlides = (post.slides || []).join('\n---\n')
  const dirty = caption !== post.caption || hashtags !== (post.hashtags || []).join(' ') || slides !== origSlides
  const total = caption.length + hashtags.length + 2

  async function save() {
    setSaving(true)
    const body = { caption, hashtags: hashtags.split(/[\s,]+/).filter(Boolean) }
    if (slides !== origSlides) body.slides = slideList
    try {
      const r = await api.editSocialPost(post.id, body)
      toast({ title: 'Draft updated', description: post.status !== 'draft' ? 'Approval was cleared; approve again to publish.' : undefined, type: 'success' })
      if (r.render_error) toast({ title: 'Media could not be re-rendered', description: r.render_error, type: 'error' })
      onSaved(r.post)
    } catch (e) {
      toast({ title: 'Could not save', description: e.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <Textarea label="Caption" rows={7} value={caption} onChange={(e) => setCaption(e.target.value)}
        error={total > 2200 ? `Caption + hashtags is ${total} characters; Instagram allows 2,200.` : ''}
        help={`${total}/2200 characters with hashtags. First line is the hook.`} />
      <Input label="Hashtags" value={hashtags} onChange={(e) => setHashtags(e.target.value)} help="5-15 recommended, separated by spaces." />
      <Textarea label="Slide text" rows={5} value={slides} onChange={(e) => setSlides(e.target.value)}
        help={`${slideList.length} slide(s). Separate slides with a line containing ---. Changing slides re-renders the media.`} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onCancel} disabled={saving}>Cancel</Button>
        <Button onClick={save} loading={saving} disabled={!dirty || saving || total > 2200}>Save changes</Button>
      </div>
    </div>
  )
}

export default function PostCard({ post, publishReady, publishBlocker, onChange, onRemoved }) {
  const { toast } = useToast()
  const [editing, setEditing] = useState(false)
  const [scheduling, setScheduling] = useState(false)
  const [when, setWhen] = useState('')
  const [pending, setPending] = useState('')
  const st = STATUS[post.status] || STATUS.draft
  const canAct = ['draft', 'failed', 'scheduled'].includes(post.status)

  async function run(action, fn, success) {
    setPending(action)
    try {
      const r = await fn()
      if (r?.post) onChange(r.post)
      toast({ title: success, type: 'success' })
      return r
    } catch (e) {
      toast({ title: `Could not ${action}`, description: e.message, type: 'error' })
    } finally {
      setPending('')
    }
  }

  const approve = () => {
    if (!window.confirm('Publish this post to Instagram now?')) return
    run('approve', () => api.approveSocialPost(post.id), 'Approved, publishing to Instagram…')
  }
  const schedule = async () => {
    const d = new Date(when)
    if (!when || Number.isNaN(d.getTime())) { toast({ title: 'Pick a date and time', type: 'error' }); return }
    const r = await run('schedule', () => api.scheduleSocialPost(post.id, d.toISOString()), `Scheduled for ${d.toLocaleString()}`)
    if (r) setScheduling(false)
  }
  const remove = async () => {
    if (!window.confirm('Delete this post and its media?')) return
    const r = await run('delete', () => api.deleteSocialPost(post.id), 'Post deleted')
    if (r) onRemoved(post.id)
  }

  return (
    <Card padded={false} className="flex flex-col">
      <div className="p-4 pb-0 flex items-center gap-2 flex-wrap">
        <Badge tone={st.tone} icon={post.status === 'approved' ? Loader2 : undefined}>{st.label}</Badge>
        <Badge>{KIND_LABEL[post.kind] || post.kind}</Badge>
        <Badge>{SOURCE_LABEL[post.source_type] || post.source_type}</Badge>
        <span className="ml-auto text-xs font-mono tabular-nums text-text-tertiary">#{post.id}</span>
      </div>
      <div className="p-4 flex flex-col gap-3">
        <MediaPreview post={post} />
        <p className="text-sm font-medium text-text-primary truncate" title={post.topic}>{post.topic}</p>
        {post.status === 'scheduled' && post.scheduled_at && (
          <p className="text-xs text-text-secondary tabular-nums">Publishes {new Date(post.scheduled_at).toLocaleString()}</p>
        )}
        {post.status === 'failed' && post.error && <p role="alert" className="text-xs text-danger">{post.error}</p>}
        {post.status === 'draft' && post.error && <p className="text-xs text-warning">{post.error}</p>}
        {post.permalink && (
          <a href={post.permalink} target="_blank" rel="noreferrer" className="text-xs text-text-primary underline inline-flex items-center gap-1">
            View on Instagram <ExternalLink size={12} aria-hidden="true" />
          </a>
        )}

        {editing ? (
          <Editor post={post} onCancel={() => setEditing(false)} onSaved={(p) => { setEditing(false); onChange(p) }} />
        ) : (
          <p className="text-sm text-text-secondary whitespace-pre-line line-clamp-4">{post.caption}</p>
        )}

        {scheduling && (
          <div className="flex items-end gap-2">
            <Input label="Publish at (your local time)" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} wrapperClassName="flex-1" />
            <Button onClick={schedule} loading={pending === 'schedule'} disabled={!!pending}>Confirm</Button>
            <Button variant="ghost" onClick={() => setScheduling(false)}>Cancel</Button>
          </div>
        )}

        {!editing && (
          <div className="flex flex-wrap gap-2 border-t border-border-subtle mt-1 pt-3">
            {canAct && (
              <>
                <Button size="sm" icon={Send} onClick={approve} loading={pending === 'approve'} disabled={!!pending || !publishReady}
                  title={publishReady ? 'Publish now' : publishBlocker}>Approve & publish</Button>
                <Button size="sm" icon={CalendarClock} onClick={() => setScheduling((v) => !v)} disabled={!!pending || !publishReady}
                  title={publishReady ? 'Schedule' : publishBlocker}>Schedule</Button>
              </>
            )}
            {['draft', 'failed', 'scheduled'].includes(post.status) && (
              <Button size="sm" variant="ghost" icon={Pencil} onClick={() => setEditing(true)} disabled={!!pending}>Edit</Button>
            )}
            {canAct && (
              <Button size="sm" variant="ghost" icon={X} onClick={() => run('reject', () => api.rejectSocialPost(post.id), 'Rejected')} disabled={!!pending}>Reject</Button>
            )}
            {post.status !== 'approved' && (
              <Button size="sm" variant="destructive" icon={Trash2} aria-label="Delete post" onClick={remove} disabled={!!pending} className="ml-auto" />
            )}
          </div>
        )}
      </div>
    </Card>
  )
}
