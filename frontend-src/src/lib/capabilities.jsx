import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from './api'
import { useAuth } from './auth'

// What this account can use right now. Source of truth is GET /api/me/capabilities;
// on older servers (404) we derive a best-effort answer from existing endpoints.

const CapabilitiesContext = createContext(null)

const EMPTY = {
  browser_automation: false,
  mailbox_configured: false,
  ai_configured: false,
  profile_complete: false,
  resume_uploaded: false,
}

// Remembers that this account has used the local browser before, so the
// "Start browser" bar stays available to the owner when the browser is stopped.
const BROWSER_SEEN_KEY = (uid) => `coolkit_browser_seen_${uid ?? 'anon'}`

async function deriveCapabilities(uid) {
  const [career, resume, settings, browser] = await Promise.allSettled([
    api.getCareerProfile(),
    api.getResumeStatus(),
    api.getAllSettings(),
    api.getBrowserStatus(),
  ])
  const val = (r) => (r.status === 'fulfilled' ? r.value : null)
  const s = val(settings)
  const b = val(browser)
  const browserActive = !!(b && (b.running || b.logged_in))
  if (browserActive) localStorage.setItem(BROWSER_SEEN_KEY(uid), 'true')
  return {
    browser_automation: browserActive || localStorage.getItem(BROWSER_SEEN_KEY(uid)) === 'true',
    mailbox_configured: !!s?.smtp?.smtp_password_set,
    ai_configured: !!(s?.nvidia?.api_key_set || s?.gemini?.api_key_set),
    profile_complete: val(career)?.profile_complete === true,
    resume_uploaded: !!val(resume)?.exists,
  }
}

export function CapabilitiesProvider({ children }) {
  const { user } = useAuth()
  const uid = user?.id ?? user?.email
  const [state, setState] = useState({ caps: EMPTY, loading: true, derived: false })

  const refresh = useCallback(async () => {
    try {
      const caps = await api.getCapabilities()
      setState({ caps: { ...EMPTY, ...caps }, loading: false, derived: false })
    } catch {
      const caps = await deriveCapabilities(uid)
      setState({ caps, loading: false, derived: true })
    }
  }, [uid])

  useEffect(() => { if (user) refresh() }, [user, refresh])

  return (
    <CapabilitiesContext.Provider value={{ ...state.caps, loading: state.loading, derived: state.derived, refresh }}>
      {children}
    </CapabilitiesContext.Provider>
  )
}

/** { browser_automation, mailbox_configured, ai_configured, profile_complete, resume_uploaded, loading, refresh } */
export function useCapabilities() {
  return useContext(CapabilitiesContext) || { ...EMPTY, loading: true, derived: false, refresh: () => {} }
}
