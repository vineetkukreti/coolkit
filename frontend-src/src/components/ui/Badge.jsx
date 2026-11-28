// Ledger Badge (DESIGN_SYSTEM.md §6.4). Colour is never the only signal.
const TONES = {
  neutral: 'bg-surface-2 text-text-secondary',
  success: 'bg-success-bg text-success',
  warning: 'bg-warning-bg text-warning',
  danger: 'bg-danger-bg text-danger',
  info: 'bg-info-bg text-info',
  interview: 'bg-interview-bg text-interview',
}

const BASE = 'inline-flex items-center gap-1.5 h-5 px-1.5 rounded-sm text-xs font-medium tabular-nums whitespace-nowrap'

export default function Badge({ tone = 'neutral', icon: Icon, className = '', children, ...rest }) {
  return (
    <span className={`${BASE} ${TONES[tone] || TONES.neutral} ${className}`} {...rest}>
      {Icon && <Icon size={12} aria-hidden="true" />}
      {children}
    </span>
  )
}

const STAGE_DOT = {
  saved: 'bg-stage-saved',
  applied: 'bg-stage-applied',
  screening: 'bg-stage-screening',
  interview: 'bg-stage-interview',
  offer: 'bg-stage-offer',
  closed: 'bg-stage-closed',
}

/** Map arbitrary pipeline status strings onto the six Ledger stages. */
export function toStage(status = '') {
  const s = String(status).toLowerCase()
  if (/offer|accept/.test(s)) return 'offer'
  if (/interview/.test(s)) return 'interview'
  if (/screen|replied|reply|respond|assess/.test(s)) return 'screening'
  if (/appl|sent|contacted|emailed/.test(s)) return 'applied'
  if (/reject|closed|archiv|withdr|ghost|declin/.test(s)) return 'closed'
  return 'saved'
}

export function StageDot({ stage, className = '' }) {
  return <span aria-hidden="true" className={`inline-block w-1.5 h-1.5 rounded-full shrink-0 ${STAGE_DOT[stage] || STAGE_DOT.saved} ${className}`} />
}

/** Neutral badge with a stage-coloured dot and the stage name. */
export function StageBadge({ stage, label, className = '' }) {
  const name = label || (stage ? stage[0].toUpperCase() + stage.slice(1) : 'Saved')
  return (
    <span className={`${BASE} bg-surface-2 text-text-secondary ${className}`}>
      <StageDot stage={stage} />
      {name}
    </span>
  )
}
