import { AlertCircle, Lock, RefreshCw } from 'lucide-react'

// Shared loading / empty / error / setup states (tokens from designs/coolkit_screen.pen).
const FOCUS = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#A855F7] focus-visible:outline-offset-2'
export const primaryBtn = `inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#A855F7] hover:bg-[#9333EA] text-white text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed ${FOCUS}`
export const secondaryBtn = `inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#1C1C27] border border-[#2A2A38] text-[#F2F2F7] text-sm font-medium hover:bg-[#2A2A38] disabled:opacity-50 ${FOCUS}`

const CARD = 'bg-[#14141C] border border-[#2A2A38] rounded-xl px-8 py-14 text-center flex flex-col items-center'

/** Skeleton rows. `rows` count, `height` px per row. */
export function Skeleton({ rows = 5, height = 48, label = 'Loading…', className = '' }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" className={`flex flex-col gap-2 ${className}`}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div
          key={i}
          aria-hidden="true"
          style={{ height }}
          className="rounded-lg bg-[#1C1C27] border border-[#2A2A38] motion-safe:animate-pulse flex items-center gap-3 px-4"
        >
          <div className="h-3 rounded bg-[#2A2A38]" style={{ width: `${40 - (i % 3) * 8}%` }} />
          <div className="h-3 w-16 rounded bg-[#2A2A38] ml-auto" />
        </div>
      ))}
    </div>
  )
}

/** Renders an `action` given as a node or as {label, onClick, icon, disabled}. */
function Action({ action, primary = true }) {
  if (!action) return null
  if (!action.label) return action
  const Icon = action.icon
  return (
    <button type="button" onClick={action.onClick} disabled={action.disabled} className={primary ? primaryBtn : secondaryBtn}>
      {Icon && <Icon size={14} aria-hidden="true" />}
      {action.label}
    </button>
  )
}

export function EmptyState({ icon: Icon, title, description, action }) {
  return (
    <div className={CARD}>
      {Icon && <Icon size={32} aria-hidden="true" className="text-[#9A9AB0] mb-3" />}
      <p className="text-[#F2F2F7] font-medium mb-1">{title}</p>
      {description && <p className="text-[#9A9AB0] text-sm max-w-md">{description}</p>}
      {action && <div className="mt-4"><Action action={action} /></div>}
    </div>
  )
}

export function ErrorState({ title = 'Something went wrong', description, onRetry, secondaryAction }) {
  return (
    <div role="alert" className={CARD}>
      <AlertCircle size={32} aria-hidden="true" className="text-[#EF4444] mb-3" />
      <p className="text-[#F2F2F7] font-medium mb-1">{title}</p>
      {description && <p className="text-[#9A9AB0] text-sm max-w-md">{description}</p>}
      {(onRetry || secondaryAction) && (
        <div className="mt-4 flex gap-2">
          {onRetry && (
            <button type="button" onClick={onRetry} className={primaryBtn}>
              <RefreshCw size={14} aria-hidden="true" /> Retry
            </button>
          )}
          <Action action={secondaryAction} primary={false} />
        </div>
      )}
    </div>
  )
}

export function SetupRequired({ title, description, action }) {
  return (
    <div className={CARD}>
      <Lock size={28} aria-hidden="true" className="text-[#A855F7] mb-3" />
      <p className="text-[#F2F2F7] font-medium mb-1">{title}</p>
      {description && <p className="text-[#9A9AB0] text-sm max-w-md">{description}</p>}
      {action && <div className="mt-4"><Action action={action} /></div>}
    </div>
  )
}
