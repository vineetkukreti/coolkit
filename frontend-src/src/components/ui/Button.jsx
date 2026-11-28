import { Loader2 } from 'lucide-react'

// Ledger Button (DESIGN_SYSTEM.md §6.1). Primary = one per screen.
export const FOCUS_RING =
  'focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-[var(--focus-outline)] focus-visible:outline-offset-2'

const BASE =
  'inline-flex items-center justify-center gap-1.5 shrink-0 rounded-md text-sm font-medium whitespace-nowrap ' +
  'transition-colors duration-[var(--motion-fast)] disabled:opacity-40 disabled:cursor-not-allowed aria-disabled:opacity-40 aria-disabled:cursor-not-allowed ' +
  FOCUS_RING

const VARIANTS = {
  primary: 'bg-accent text-on-accent enabled:hover:bg-accent-hover',
  secondary: 'bg-surface border border-border text-text-primary enabled:hover:bg-surface-2',
  ghost: 'bg-transparent text-text-secondary enabled:hover:bg-surface-2 enabled:hover:text-text-primary',
  destructive: 'bg-transparent text-danger enabled:hover:bg-danger-bg',
}

const SIZES = {
  sm: 'h-7 px-3',
  md: 'h-8 px-3',
  lg: 'h-10 px-4',
}
const ICON_ONLY = { sm: 'h-7 w-7 px-0', md: 'h-8 w-8 px-0', lg: 'h-10 w-10 px-0' }

/** Class string for non-<button> elements (e.g. <Link>) that need button styling. */
export function buttonClass({ variant = 'secondary', size = 'md', iconOnly = false, className = '' } = {}) {
  return `${BASE} ${VARIANTS[variant] || VARIANTS.secondary} ${iconOnly ? ICON_ONLY[size] : SIZES[size]} ${className}`
}

/**
 * @param {'primary'|'secondary'|'ghost'|'destructive'} variant
 * @param {'sm'|'md'|'lg'} size
 * icon: lucide component; loading replaces it with a spinner and sets aria-busy.
 * Icon-only buttons (no children) must pass aria-label.
 */
export default function Button({
  variant = 'secondary', size = 'md', icon: Icon, loading = false, type = 'button',
  className = '', children, disabled, ...rest
}) {
  const iconOnly = !children
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={buttonClass({ variant, size, iconOnly, className })}
      {...rest}
    >
      {loading
        ? <Loader2 size={16} aria-hidden="true" className="animate-spin" />
        : Icon && <Icon size={16} aria-hidden="true" />}
      {children}
    </button>
  )
}
