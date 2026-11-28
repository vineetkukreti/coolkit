import { useId } from 'react'

// Ledger Input / Select / Textarea (DESIGN_SYSTEM.md §6.2). Label is always visible.
export const FIELD_CLASS =
  'w-full bg-surface border border-border rounded-md px-3 text-sm text-text-primary placeholder:text-text-tertiary ' +
  'transition-colors duration-[var(--motion-fast)] hover:border-text-tertiary ' +
  'focus:outline-none focus:border-accent focus:shadow-[0_0_0_3px_var(--focus-ring)] ' +
  'disabled:opacity-40 disabled:bg-surface-2 disabled:cursor-not-allowed ' +
  'read-only:bg-surface-2 read-only:hover:border-border ' +
  'aria-invalid:border-danger'

function Field({ label, error, help, id, children, className = '' }) {
  return (
    <div className={`flex flex-col gap-1.5 ${className}`}>
      {label && <label htmlFor={id} className="text-[13px] font-medium text-text-secondary">{label}</label>}
      {children}
      {error
        ? <p id={`${id}-err`} className="text-xs font-medium text-danger">{error}</p>
        : help && <p id={`${id}-help`} className="text-xs text-text-tertiary">{help}</p>}
    </div>
  )
}

function useFieldIds(idProp, error, help) {
  const auto = useId()
  const id = idProp || auto
  const describedBy = error ? `${id}-err` : help ? `${id}-help` : undefined
  return { id, describedBy }
}

export default function Input({ label, error, help, id: idProp, className = '', wrapperClassName = '', ...rest }) {
  const { id, describedBy } = useFieldIds(idProp, error, help)
  return (
    <Field label={label} error={error} help={help} id={id} className={wrapperClassName}>
      <input id={id} aria-invalid={error ? true : undefined} aria-describedby={describedBy}
        className={`h-9 ${FIELD_CLASS} ${className}`} {...rest} />
    </Field>
  )
}

export function Textarea({ label, error, help, id: idProp, className = '', wrapperClassName = '', rows = 4, ...rest }) {
  const { id, describedBy } = useFieldIds(idProp, error, help)
  return (
    <Field label={label} error={error} help={help} id={id} className={wrapperClassName}>
      <textarea id={id} rows={rows} aria-invalid={error ? true : undefined} aria-describedby={describedBy}
        className={`py-2 ${FIELD_CLASS} ${className}`} {...rest} />
    </Field>
  )
}

export function Select({ label, error, help, id: idProp, className = '', wrapperClassName = '', children, ...rest }) {
  const { id, describedBy } = useFieldIds(idProp, error, help)
  return (
    <Field label={label} error={error} help={help} id={id} className={wrapperClassName}>
      <select id={id} aria-invalid={error ? true : undefined} aria-describedby={describedBy}
        className={`h-9 ${FIELD_CLASS} ${className}`} {...rest}>{children}</select>
    </Field>
  )
}
