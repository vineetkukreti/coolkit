import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Images } from 'lucide-react'
import { api } from '../lib/api'
import { PageHeader, Skeleton, EmptyState, ErrorState } from '../components/ui'
import GeneratePanel from '../components/social/GeneratePanel'
import PostCard, { STATUS } from '../components/social/PostCard'
import SocialSettingsCard from '../components/social/SocialSettingsCard'

const FILTERS = ['all', 'draft', 'scheduled', 'published', 'failed', 'rejected']

export default function SocialStudio() {
  const [params, setParams] = useSearchParams()
  const filter = FILTERS.includes(params.get('status')) ? params.get('status') : 'all'
  const [posts, setPosts] = useState(null)
  const [error, setError] = useState('')
  const [cfg, setCfg] = useState(null)
  const [cfgError, setCfgError] = useState('')
  const pollRef = useRef(null)

  const loadPosts = useCallback(() => {
    return api.getSocialPosts()
      .then((r) => { setPosts(r.posts || []); setError('') })
      .catch((e) => setError(e.message))
  }, [])

  const loadSettings = useCallback(() => {
    return api.getSocialSettings()
      .then((r) => { setCfg(r); setCfgError('') })
      .catch((e) => setCfgError(e.message))
  }, [])

  useEffect(() => { loadPosts(); loadSettings() }, [loadPosts, loadSettings])

  // Poll only while something is being published in the background.
  const publishing = (posts || []).some((p) => p.status === 'approved')
  useEffect(() => {
    if (!publishing) return undefined
    pollRef.current = setInterval(loadPosts, 4000)
    return () => clearInterval(pollRef.current)
  }, [publishing, loadPosts])

  const upsert = (post) => setPosts((list) => {
    const rest = (list || []).filter((p) => p.id !== post.id)
    return [post, ...rest].sort((a, b) => b.id - a.id)
  })
  const remove = (id) => setPosts((list) => (list || []).filter((p) => p.id !== id))
  const onSettingsSaved = () => loadSettings()

  const visible = (posts || []).filter((p) => filter === 'all' || p.status === filter || (filter === 'scheduled' && p.status === 'approved'))
  const counts = Object.fromEntries(FILTERS.map((f) => [f, f === 'all' ? (posts || []).length : (posts || []).filter((p) => p.status === f).length]))

  return (
    <div className="pb-8">
      <PageHeader title="Social Studio"
        purpose="Drafts Instagram posts about your projects and learning. Nothing is posted until you approve or schedule it." />

      <div className="px-8 mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <GeneratePanel ffmpegAvailable={cfg?.settings?.ffmpeg_available ?? true} onCreated={upsert} />
        {cfgError ? (
          <ErrorState title="Couldn't load Social settings" description={cfgError} onRetry={loadSettings} />
        ) : !cfg ? (
          <Skeleton rows={4} height={56} label="Loading settings…" />
        ) : (
          <SocialSettingsCard settings={cfg.settings} publishBlocker={cfg.publish_blocker} onSaved={onSettingsSaved} />
        )}
      </div>

      <section className="px-8 mt-8" aria-labelledby="posts-heading">
        <div className="flex flex-wrap items-center gap-3 mb-4">
          <h2 id="posts-heading" className="text-[15px] font-semibold text-text-primary">Posts</h2>
          <div role="tablist" aria-label="Filter by status" className="flex flex-wrap gap-1">
            {FILTERS.map((f) => (
              <button key={f} type="button" role="tab" aria-selected={filter === f}
                onClick={() => setParams(f === 'all' ? {} : { status: f }, { replace: true })}
                className={`h-7 px-2.5 rounded-md text-xs font-medium tabular-nums ${filter === f ? 'bg-accent-subtle text-text-primary' : 'text-text-secondary hover:bg-surface-2'}`}>
                {f === 'all' ? 'All' : STATUS[f].label} {counts[f] ? `(${counts[f]})` : ''}
              </button>
            ))}
          </div>
        </div>

        {error ? (
          <ErrorState title="Couldn't load posts" description={error} onRetry={loadPosts} />
        ) : posts === null ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {[0, 1, 2].map((i) => <Skeleton key={i} rows={1} height={420} label="Loading posts…" />)}
          </div>
        ) : visible.length === 0 ? (
          posts.length === 0 ? (
            <EmptyState icon={Images} title="No drafts yet"
              description="Write a study note or pick a project above and generate your first draft. You'll review it before anything is posted." />
          ) : (
            <EmptyState icon={Images} title="No posts with this status"
              action={{ label: 'Show all', onClick: () => setParams({}, { replace: true }) }} />
          )
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {visible.map((p) => (
              <PostCard key={p.id} post={p} publishReady={!!cfg?.publish_ready} publishBlocker={cfg?.publish_blocker}
                onChange={upsert} onRemoved={remove} />
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
