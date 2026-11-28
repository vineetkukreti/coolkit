import { Link, useLocation } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import { useJourney, nextStepElsewhere } from '../../lib/journey'
import { FOCUS_RING } from './Button'

/**
 * Page title + one line saying what the page is for, plus a quiet "Next:" link
 * to the user's current journey step when that step lives on another page.
 * `children` renders below (tabs). `actions` renders top-right.
 */
export default function PageHeader({ title, purpose, actions, showNext = true, className = '', children }) {
  const { pathname } = useLocation()
  const journey = useJourney()
  const next = showNext ? nextStepElsewhere(journey, pathname) : null

  return (
    <header className={`px-8 pt-8 ${className}`}>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl leading-8 font-semibold tracking-[-0.015em] text-text-primary">{title}</h1>
          {purpose && <p className="text-sm text-text-secondary mt-1">{purpose}</p>}
          {next && (
            <p className="text-[13px] text-text-secondary mt-2">
              Next:{' '}
              <Link to={next.to} className={`inline-flex items-center gap-1 font-medium text-text-primary underline underline-offset-2 rounded-sm ${FOCUS_RING}`}>
                {next.title} <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </p>
          )}
        </div>
        {actions && <div className="flex items-center gap-2 shrink-0">{actions}</div>}
      </div>
      {children && <div className="mt-4">{children}</div>}
    </header>
  )
}
