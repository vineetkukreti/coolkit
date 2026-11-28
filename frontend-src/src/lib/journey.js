import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { useCapabilities } from './capabilities'

// The six-step job-search journey shown on Today and used for "Next:" hints.
// Keys must match GET /api/journey `steps[].key`; if the server uses different
// keys we fall back to matching by position.
export const JOURNEY_STEPS = [
  { key: 'profile', title: 'Set up your profile', to: '/settings?section=preferences', cta: 'Set up profile', page: 'Settings' },
  { key: 'find', title: 'Find jobs that fit', to: '/find', cta: 'Find jobs', page: 'Discover' },
  { key: 'save', title: 'Save the best ones to your pipeline', to: '/find', cta: 'Review jobs', page: 'Discover' },
  { key: 'apply', title: 'Apply', to: '/apply', cta: 'Start applying', page: 'Apply' },
  { key: 'outreach', title: 'Reach out to people', to: '/outreach', cta: 'Write outreach', page: 'Outreach' },
  { key: 'track', title: 'Track replies and interviews', to: '/inbox', cta: 'Open inbox', page: 'Inbox' },
]

export const SEARCHED_KEY = 'coolkit_has_searched'
const DISMISS_KEY = 'coolkit_journey_dismissed'

const count = (v, ...keys) => {
  if (Array.isArray(v)) return v.length
  for (const k of keys) if (Array.isArray(v?.[k])) return v[k].length
  return 0
}

/** Best-effort journey for servers without /api/journey. */
async function deriveJourney(profileComplete) {
  const [apps, stats, emails, pipeline, inbox] = await Promise.allSettled([
    api.getApplications(),
    api.getStats(),
    api.getEmailHistory(),
    api.getPipeline(),
    api.getJobEmails('', true),
  ])
  const v = (r) => (r.status === 'fulfilled' ? r.value : null)
  const appCount = count(v(apps), 'applications')
  const pipelineCount = count(v(pipeline), 'leads', 'items')
  const done = {
    profile: !!profileComplete,
    find: localStorage.getItem(SEARCHED_KEY) === 'true' || appCount > 0,
    save: appCount > 0 || pipelineCount > 0,
    apply: (v(stats)?.applied ?? 0) > 0,
    outreach: count(v(emails), 'history') > 0,
    track: count(v(inbox), 'emails') > 0,
  }
  return JOURNEY_STEPS.map((s) => ({ key: s.key, done: done[s.key] }))
}

function merge(serverSteps) {
  return JOURNEY_STEPS.map((s, i) => {
    const hit = serverSteps.find((x) => x.key === s.key) ?? serverSteps[i]
    return { ...s, done: !!hit?.done }
  })
}

/**
 * { steps:[{key,title,to,cta,done}], nextKey, doneCount, loading, derived, dismissed, dismiss, show, refresh }
 * `derived` is true when /api/journey was unavailable and progress was estimated.
 */
export function useJourney() {
  const caps = useCapabilities()
  const [state, setState] = useState({ steps: merge([]), nextKey: 'profile', loading: true, derived: false })
  const [dismissed, setDismissed] = useState(() => localStorage.getItem(DISMISS_KEY) === 'true')

  const load = useCallback(async () => {
    let raw
    let derived = false
    let nextKey
    try {
      const r = await api.getJourney()
      raw = Array.isArray(r?.steps) ? r.steps : []
      nextKey = r?.next
    } catch {
      derived = true
      raw = await deriveJourney(caps.profile_complete).catch(() => [{ key: 'profile', done: caps.profile_complete }])
    }
    const steps = merge(raw)
    if (!steps.some((s) => s.key === nextKey)) nextKey = steps.find((s) => !s.done)?.key ?? null
    setState({ steps, nextKey, loading: false, derived })
  }, [caps.profile_complete])

  useEffect(() => { if (!caps.loading) load() }, [caps.loading, load])

  const dismiss = useCallback((v = true) => {
    if (v) localStorage.setItem(DISMISS_KEY, 'true')
    else localStorage.removeItem(DISMISS_KEY)
    setDismissed(v)
  }, [])

  const doneCount = state.steps.filter((s) => s.done).length
  return {
    ...state,
    doneCount,
    total: JOURNEY_STEPS.length,
    complete: doneCount === JOURNEY_STEPS.length,
    dismissed,
    dismiss,
    refresh: load,
  }
}

/** The journey's current step, unless it lives on `pathname` (no point linking to the page you're on). */
export function nextStepElsewhere(journey, pathname) {
  if (journey.loading || journey.complete || !journey.nextKey) return null
  const step = journey.steps.find((s) => s.key === journey.nextKey)
  if (!step || step.to.split('?')[0] === pathname) return null
  return step
}
