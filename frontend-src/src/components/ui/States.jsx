import { Link } from 'react-router-dom'
import { AlertCircle, Lock, RefreshCw } from 'lucide-react'
import Button, { buttonClass } from './Button'

// Shared loading / empty / error / setup states (DESIGN_SYSTEM.md §6.10).
// Class-string exports kept for pages that style <button>/<Link> directly.
export const primaryBtn = buttonClass({ variant: 'primary' })
export const secondaryBtn = buttonClass({ variant: 'secondary' })

// States sit inside the region they replace: no card of their own.
const REGION = 'px-6 py-12 text-center flex flex-col items-center'

/** Skeleton rows at real row heights. `rows` count, `height` px per row. */
export function Skeleton({ rows = 5, height = 44, label = 'Loading…', className = '' }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={`flex flex-col gap-2 ${className}`}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div
          key={i}
          aria-hidden="true"
          style={{ height }}
          className="rounded-sm bg-surface-2 motion-safe:animate-pulse"
        />
      ))}
    </div>
  )
}

/** Renders an `action` given as a node or as {label, onClick | to, icon, disabled, primary}. */
function Action({ action, primary = false }) {
  if (!action) return null
  if (!action.label) return action
  const variant = action.primary ?? primary ? 'primary' : 'secondary'
  if (action.to) {
    const Icon = action.icon
    return (
      <Link to={action.to} className={buttonClass({ variant })}>
        {Icon && <Icon size={16} aria-hidden="true" />}
        {action.label}
      </Link>
    )
  }
  return (
    <Button
      variant={variant}
      icon={action.icon}
      onClick={action.onClick}
      disabled={action.disabled}
    >
      {action.label}
    </Button>
  )
}

export function EmptyState({ icon: Icon, title, description, action, secondaryAction }) {
  return (
    <div className={REGION}>
      {Icon && <Icon size={16} aria-hidden="true" className="text-text-tertiary mb-2" />}
      <p className="text-[15px] leading-[22px] font-semibold text-text-primary mb-1">{title}</p>
      {description && <p className="text-text-secondary text-sm max-w-md">{description}</p>}
      {(action || secondaryAction) && (
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <Action action={action} />
          <Action action={secondaryAction && secondaryAction.label ? { ...secondaryAction, primary: false } : secondaryAction} />
        </div>
      )}
    </div>
  )
}

export function ErrorState({ title = "Couldn't load this", description, onRetry, secondaryAction }) {
  return (
    <div role="alert" className={REGION}>
      <AlertCircle size={16} aria-hidden="true" className="text-danger mb-2" />
      <p className="text-[15px] leading-[22px] font-semibold text-text-primary mb-1">{title}</p>
      {description && <p className="text-text-secondary text-sm max-w-md">{description}</p>}
      {(onRetry || secondaryAction) && (
        <div className="mt-4 flex gap-2">
          {onRetry && <Button icon={RefreshCw} onClick={onRetry}>Retry</Button>}
          <Action action={secondaryAction} />
        </div>
      )}
    </div>
  )
}

export function SetupRequired({ title, description, action, secondaryAction }) {
  return (
    <div className={REGION}>
      <Lock size={16} aria-hidden="true" className="text-text-tertiary mb-2" />
      <p className="text-[15px] leading-[22px] font-semibold text-text-primary mb-1">{title}</p>
      {description && <p className="text-text-secondary text-sm max-w-md">{description}</p>}
      {(action || secondaryAction) && (
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          <Action action={action} primary />
          <Action action={secondaryAction && secondaryAction.label ? { ...secondaryAction, primary: false } : secondaryAction} />
        </div>
      )}
    </div>
  )
}
