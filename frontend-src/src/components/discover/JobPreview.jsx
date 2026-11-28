import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bookmark, Check, ExternalLink, EyeOff, FileSignature, CircleCheck, CircleAlert, Circle } from 'lucide-react'
import { api } from '../../lib/api'
import Button, { FOCUS_RING } from '../ui/Button'
import Badge from '../ui/Badge'
import { Skeleton, EmptyState } from '../ui/States'

const TONE_ICON = { success: CircleCheck, warning: CircleAlert, neutral: Circle }
const TONE_TEXT = { success: 'text-success', warning: 'text-warning', neutral: 'text-text-tertiary' }

export function fitTone(fit) {
  if (fit == null) return 'neutral'
  return fit >= 75 ? 'success' : fit >= 50 ? 'warning' : 'neutral'
}

export function postedLabel(posted) {
  if (!posted) return null
  const d = new Date(posted)
  if (Number.isNaN(d.getTime())) return posted
  const days = Math.floor((Date.now() - d.getTime()) / 86400000)
  return days <= 0 ? 'Posted today' : days === 1 ? 'Posted yesterday' : `Posted ${days} days ago`
}

const SIGNAL_TONE = { hiring: 'success', growing: 'success', positive: 'success', layoffs: 'danger', negative: 'danger', caution: 'warning' }

/** Right-hand preview: details, fit, why you match, signals, actions. */
export default function JobPreview({ job, why, saved, busy, onSave, onPrepare, onHide }) {
  if (!job) {
    return <EmptyState title="Select a job" description="Use the arrow keys or click a result to see why it fits you." />
  }
  const fit = why?.fit
  const signal = why?.company_signal
  const posted = postedLabel(job.posted)
  return (
    <article aria-labelledby="preview-title" className="flex flex-col gap-5 p-6">
      <header>
        <p className="text-[13px] text-text-secondary">{job.company || 'Unknown company'}</p>
        <h2 id="preview-title" className="text-lg leading-[26px] font-semibold text-text-primary">{job.title}</h2>
        <p className="text-[13px] text-text-tertiary mt-0.5">{[job.location, job.platform].filter(Boolean).join(' · ')}</p>
      </header>

      <div className="flex flex-wrap gap-2">
        {job.is_search_link ? (
          <a href={job.url} target="_blank" rel="noopener noreferrer"
            className={`inline-flex items-center gap-1.5 h-8 px-3 rounded-md bg-accent text-on-accent text-sm font-medium hover:bg-accent-hover ${FOCUS_RING}`}>
            <ExternalLink size={16} aria-hidden="true" /> Open search on {job.platform}
          </a>
        ) : (
          <>
            <Button variant="primary" icon={FileSignature} loading={busy === 'prepare'} disabled={!!busy} onClick={onPrepare}>
              Prepare application
            </Button>
            {saved
              ? <span className="inline-flex items-center gap-1.5 h-8 px-2 text-sm text-text-secondary"><Check size={16} aria-hidden="true" /> Saved</span>
              : <Button icon={Bookmark} loading={busy === 'save'} disabled={!!busy} onClick={onSave}>Save to pipeline</Button>}
            <Button variant="ghost" icon={EyeOff} disabled={!!busy} onClick={onHide}>Hide</Button>
          </>
        )}
      </div>

      {!job.is_search_link && (
        <section aria-labelledby="why-h">
          <div className="flex items-center justify-between mb-2">
            <h3 id="why-h" className="text-[15px] leading-[22px] font-semibold text-text-primary">Why you match</h3>
            {fit != null && <Badge tone={fitTone(fit)}>{fit}% fit</Badge>}
          </div>
          {!why ? <Skeleton rows={4} height={20} label="Scoring fit…" />
            : why.error ? <p className="text-[13px] text-danger">Couldn't score this job: {why.error}</p>
            : (
              <ul className="flex flex-col gap-2">
                {why.bullets.map((b, i) => {
                  const Icon = TONE_ICON[b.tone] || Circle
                  return (
                    <li key={i} className="flex gap-2 text-sm text-text-primary">
                      <Icon size={16} aria-hidden="true" className={`shrink-0 mt-0.5 ${TONE_TEXT[b.tone] || TONE_TEXT.neutral}`} />
                      <span>{b.text}</span>
                    </li>
                  )
                })}
              </ul>
            )}
          {why?.status === 'needs_profile' && (
            <Link to="/settings?tab=preferences" className={`inline-block mt-2 text-[13px] font-medium underline underline-offset-2 text-text-primary rounded-sm ${FOCUS_RING}`}>
              Complete your profile
            </Link>
          )}
          <p className="text-xs text-text-tertiary mt-2">Based on the title, company and location in the listing compared with your profile.</p>
        </section>
      )}

      <section aria-labelledby="signals-h">
        <h3 id="signals-h" className="text-[15px] leading-[22px] font-semibold text-text-primary mb-2">Signals</h3>
        <dl className="grid grid-cols-[96px_1fr] gap-y-1.5 text-[13px]">
          <dt className="text-text-tertiary">Posted</dt><dd className="text-text-primary">{posted || 'Unknown'}</dd>
          <dt className="text-text-tertiary">Source</dt><dd className="text-text-primary">{job.platform || 'Unknown'}</dd>
          <dt className="text-text-tertiary">Company</dt>
          <dd className="text-text-primary">
            {signal
              ? <><Badge tone={SIGNAL_TONE[String(signal.signal).toLowerCase()] || 'neutral'}>{signal.signal}</Badge>
                  {signal.reasons?.length > 0 && <span className="block text-text-secondary mt-1">{signal.reasons.join('; ')}</span>}</>
              : 'No company signal yet'}
          </dd>
        </dl>
        {job.url && !job.is_search_link && (
          <a href={job.url} target="_blank" rel="noopener noreferrer"
            className={`inline-flex items-center gap-1 mt-3 text-[13px] text-text-primary underline underline-offset-2 rounded-sm ${FOCUS_RING}`}>
            View original posting <ExternalLink size={14} aria-hidden="true" />
          </a>
        )}
      </section>
    </article>
  )
}

/** Hook: fetch why-match for the visible jobs once per URL. */
export function useWhyMatch(jobs) {
  const [map, setMap] = useState({})
  useEffect(() => {
    let cancelled = false
    const todo = jobs.filter((j) => !j.is_search_link && !(j.url in map)).slice(0, 40)
    if (!todo.length) return
    Promise.allSettled(todo.map((j) => api.whyMatch(j))).then((res) => {
      if (cancelled) return
      setMap((m) => {
        const next = { ...m }
        res.forEach((r, i) => { next[todo[i].url] = r.status === 'fulfilled' ? r.value : { error: r.reason?.message || 'failed', bullets: [] } })
        return next
      })
    })
    return () => { cancelled = true }
  }, [jobs]) // eslint-disable-line react-hooks/exhaustive-deps
  return map
}
