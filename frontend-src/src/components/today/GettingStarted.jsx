import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, Mail, Cpu, ArrowRight } from 'lucide-react'
import { api } from '../../lib/api'
import Card from '../ui/Card'
import { buttonClass, FOCUS_RING } from '../ui/Button'
import { Skeleton } from '../ui/States'

// Design frame "01a Today · New user". One primary button: the current step.

function findLink(roles, locations) {
  if (!roles.length) return '/find'
  const qs = new URLSearchParams({ q: roles[0], auto: '1' })
  if (locations[0]) qs.set('loc', locations[0])
  return `/find?${qs}`
}

function stepDetail(step, roles, locations) {
  switch (step.key) {
    case 'profile': return 'Tell us the roles, places and pay you want. Everything else is ranked against this.'
    case 'find': {
      if (!roles.length) return 'Search job boards for roles that match your profile.'
      const r = roles.slice(0, 2).join(' or ')
      return `Search for ${r} jobs${locations.length ? ` in ${locations.slice(0, 2).join(' or ')}` : ''}.`
    }
    case 'save': return 'Keep the jobs worth applying to. Saved jobs go to your pipeline.'
    case 'apply': return 'We prepare each application. You review it before anything is submitted.'
    case 'outreach': return 'Email a recruiter or hiring manager at the companies you applied to.'
    case 'track': return 'Replies, interview invites and rejections show up in your inbox.'
    default: return ''
  }
}

function StepRow({ step, index, state, roles, locations }) {
  const done = state === 'done'
  const current = state === 'current'
  const to = step.key === 'find' ? findLink(roles, locations) : step.to
  return (
    <li
      aria-current={current ? 'step' : undefined}
      className={`flex items-start gap-3 px-5 py-4 ${current ? 'bg-accent-subtle shadow-[inset_2px_0_0_var(--accent)]' : ''}`}
    >
      <span
        aria-hidden="true"
        className={`mt-0.5 flex items-center justify-center w-6 h-6 rounded-full text-xs font-semibold tabular-nums shrink-0 ${
          done ? 'bg-success-bg text-success' : current ? 'bg-accent text-on-accent' : 'bg-surface-2 text-text-secondary'
        }`}
      >
        {done ? <Check size={14} /> : index + 1}
      </span>
      <div className="flex-1 min-w-0">
        <p className={`text-sm font-medium ${done || current ? 'text-text-primary' : 'text-text-secondary'}`}>
          <span className="sr-only">Step {index + 1}{done ? ', done' : current ? ', current' : ''}: </span>
          {step.title}
        </p>
        {!done && (
          <p className="text-[13px] leading-[18px] text-text-secondary mt-0.5">{stepDetail(step, roles, locations)}</p>
        )}
      </div>
      {current && (
        <Link to={to} className={buttonClass({ variant: 'primary', className: 'self-center' })}>
          {step.cta} <ArrowRight size={16} aria-hidden="true" />
        </Link>
      )}
      {done && <span className="text-xs text-text-secondary self-center">Done</span>}
    </li>
  )
}

export default function GettingStarted({ journey, caps }) {
  const [career, setCareer] = useState({ roles: [], locations: [] })

  useEffect(() => {
    let cancelled = false
    api.getCareerProfile()
      .then((r) => { if (!cancelled) setCareer({ roles: r.profile?.target_roles || [], locations: r.profile?.locations || [] }) })
      .catch(() => {})
    return () => { cancelled = true }
  }, [])

  const { steps, nextKey, doneCount, total, loading, derived } = journey
  const pct = Math.round((doneCount / total) * 100)
  const optional = [
    !caps.mailbox_configured && { icon: Mail, label: 'Connect your mailbox', why: 'Send outreach and track replies from your own address.', to: '/settings?section=email' },
    !caps.ai_configured && { icon: Cpu, label: 'Add an AI key', why: 'Better job matching and drafts. Without one, simpler rules are used.', to: '/settings?section=ai' },
  ].filter(Boolean)

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_320px] gap-6 items-start">
      <Card padded={false} aria-labelledby="journey-title">
        <div className="px-5 pt-5 pb-4 border-b border-border-subtle">
          <div className="flex items-center justify-between gap-3">
            <h2 id="journey-title" className="text-[15px] leading-[22px] font-semibold text-text-primary">Getting started</h2>
            <span className="text-[13px] text-text-secondary tabular-nums">{doneCount} of {total} done</span>
          </div>
          <div
            role="progressbar"
            aria-label="Getting started progress"
            aria-valuemin={0}
            aria-valuemax={total}
            aria-valuenow={doneCount}
            aria-valuetext={`${doneCount} of ${total} steps done`}
            className="mt-3 h-1.5 rounded-full bg-surface-2 overflow-hidden"
          >
            <div className="h-full bg-accent rounded-full transition-[width] duration-[var(--motion-fast)]" style={{ width: `${pct}%` }} />
          </div>
          {derived && !loading && (
            <p className="text-xs text-text-tertiary mt-2">Progress is estimated from your activity.</p>
          )}
        </div>
        {loading ? (
          <div className="p-5"><Skeleton rows={6} height={52} label="Loading your progress…" /></div>
        ) : (
          <ol className="divide-y divide-border-subtle">
            {steps.map((s, i) => (
              <StepRow
                key={s.key}
                step={s}
                index={i}
                state={s.done ? 'done' : s.key === nextKey ? 'current' : 'future'}
                roles={career.roles}
                locations={career.locations}
              />
            ))}
          </ol>
        )}
      </Card>

      <div className="flex flex-col gap-6">
        <Card title="How coolkit works">
          <ul className="flex flex-col gap-3 text-sm text-text-secondary list-disc pl-5">
            <li>Your profile tells coolkit what you want. Every job gets a match score against it.</li>
            <li>Saved jobs live in your pipeline, from saved to offer.</li>
            <li>Nothing is sent or submitted without your review.</li>
            <li>Replies are sorted in your inbox so you know what needs an answer.</li>
          </ul>
        </Card>
        {optional.length > 0 && !caps.loading && (
          <Card title="Optional setup">
            <ul className="flex flex-col divide-y divide-border-subtle -my-2">
              {optional.map(({ icon: Icon, label, why, to }) => (
                <li key={to} className="py-2">
                  <Link to={to} className={`flex items-start gap-3 rounded-md p-1 -m-1 hover:bg-surface-2 group ${FOCUS_RING}`}>
                    <Icon size={16} aria-hidden="true" className="text-text-secondary mt-0.5 shrink-0" />
                    <span className="min-w-0">
                      <span className="block text-sm font-medium text-text-primary">{label}</span>
                      <span className="block text-[13px] leading-[18px] text-text-secondary">{why}</span>
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>
        )}
      </div>
    </div>
  )
}
