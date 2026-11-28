import { useEffect, useId, useState } from 'react'
import { CheckCircle2, AlertCircle, Loader2, X, KeyRound, Send, Trash2 } from 'lucide-react'

import { buttonClass, FOCUS_RING } from '../ui/Button'
import { FIELD_CLASS } from '../ui/Input'
import UICard from '../ui/Card'
import Badge from '../ui/Badge'

// Settings helpers, built on the shared Ledger primitives in components/ui/.
export const FOCUS = FOCUS_RING
// Callers append their own border colour state; FIELD_CLASS already carries the default border.
export const INPUT = `${FIELD_CLASS} py-2`
export const BTN_PRIMARY = buttonClass({ variant: 'primary' })
export const BTN_SECONDARY = buttonClass({ variant: 'secondary' })
export const BTN_DANGER = buttonClass({ variant: 'destructive' })

export function SectionHeader({ title, description }) {
  return (
    <header className="mb-6">
      <h2 className="text-lg font-semibold text-text-primary">{title}</h2>
      {description && <p className="text-sm text-text-secondary mt-1">{description}</p>}
    </header>
  )
}

export function Card({ title, icon: Icon, badge, action, children }) {
  return (
    <UICard padded={false}>
      {title && (
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-border-subtle">
          <div className="flex items-center gap-2.5 min-w-0">
            {Icon && <Icon size={16} aria-hidden="true" className="text-text-tertiary shrink-0" />}
            <h3 className="text-[15px] leading-[22px] font-semibold text-text-primary truncate">{title}</h3>
          </div>
          <div className="flex items-center gap-2 shrink-0">{badge}{action}</div>
        </div>
      )}
      <div className="p-5">{children}</div>
    </UICard>
  )
}

export function StatusPill({ ok, okText = 'Configured', badText = 'Not set' }) {
  return ok
    ? <Badge tone="success" icon={CheckCircle2}>{okText}</Badge>
    : <Badge tone="warning" icon={AlertCircle}>{badText}</Badge>
}

/** Label + control + help/error. `children` is a render fn receiving {id, describedBy, invalid}. */
export function Field({ label, help, error, required, children, className = '' }) {
  const id = useId()
  const helpId = `${id}-help`
  return (
    <div className={className}>
      <label htmlFor={id} className="block text-[13px] font-medium text-text-secondary mb-1.5">
        {label}
        {required && <span className="text-danger ml-0.5" aria-hidden="true">*</span>}
      </label>
      {children({ id, describedBy: help || error ? helpId : undefined, invalid: !!error })}
      {error ? (
        <p id={helpId} className="text-xs text-danger mt-1.5 flex items-center gap-1">
          <AlertCircle size={12} aria-hidden="true" /> {error}
        </p>
      ) : help ? (
        <p id={helpId} className="text-xs text-text-secondary mt-1.5">{help}</p>
      ) : null}
    </div>
  )
}

export function TextField({ label, help, error, required, value, onChange, onBlur, type = 'text', placeholder, autoComplete, mono, className, min, max }) {
  return (
    <Field label={label} help={help} error={error} required={required} className={className}>
      {({ id, describedBy, invalid }) => (
        <input
          id={id}
          type={type}
          value={value ?? ''}
          min={min}
          max={max}
          onChange={(e) => onChange(e.target.value)}
          onBlur={onBlur}
          placeholder={placeholder}
          autoComplete={autoComplete}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          className={`${INPUT} ${invalid ? 'border-danger' : 'border-border'} ${mono ? 'font-mono' : ''}`}
        />
      )}
    </Field>
  )
}

export function SelectField({ label, help, error, value, onChange, options, placeholder, className }) {
  return (
    <Field label={label} help={help} error={error} className={className}>
      {({ id, describedBy, invalid }) => (
        <select
          id={id}
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={invalid || undefined}
          aria-describedby={describedBy}
          className={`${INPUT} ${invalid ? 'border-danger' : 'border-border'}`}
        >
          {placeholder !== undefined && <option value="">{placeholder}</option>}
          {options.map((o) => {
            const v = typeof o === 'string' ? o : o.value
            const l = typeof o === 'string' ? o : o.label
            return <option key={v} value={v}>{l}</option>
          })}
        </select>
      )}
    </Field>
  )
}

/** Chips input for string lists. Enter or comma adds; Backspace on empty removes last. */
export function ChipsInput({ label, help, value = [], onChange, placeholder = 'Type and press Enter', suggestions = [], lowercase = false }) {
  const id = useId()
  const [draft, setDraft] = useState('')
  const listId = `${id}-suggest`

  function add(raw) {
    const parts = raw.split(',').map((s) => (lowercase ? s.trim().toLowerCase() : s.trim())).filter(Boolean)
    const next = [...value]
    for (const p of parts) if (!next.some((x) => x.toLowerCase() === p.toLowerCase())) next.push(p)
    if (next.length !== value.length) onChange(next)
    setDraft('')
  }

  const unused = suggestions.filter((s) => !value.some((v) => v.toLowerCase() === s.toLowerCase()))

  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-text-secondary mb-1.5">{label}</label>
      <div className="flex flex-wrap items-center gap-1.5 p-1.5 min-h-9 bg-surface border border-border rounded-md hover:border-text-tertiary focus-within:border-accent focus-within:shadow-[0_0_0_3px_var(--focus-ring)]">
        {value.map((v) => (
          <span key={v} className="inline-flex items-center gap-1 pl-2.5 pr-1 py-1 rounded-sm bg-surface-2 text-text-secondary text-xs font-medium">
            {v}
            <button type="button" onClick={() => onChange(value.filter((x) => x !== v))} aria-label={`Remove ${v}`} className={`rounded p-0.5 hover:bg-surface-2 ${FOCUS}`}>
              <X size={12} aria-hidden="true" />
            </button>
          </span>
        ))}
        <input
          id={id}
          list={unused.length ? listId : undefined}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if ((e.key === 'Enter' || e.key === ',') && draft.trim()) { e.preventDefault(); add(draft) }
            else if (e.key === 'Backspace' && !draft && value.length) onChange(value.slice(0, -1))
          }}
          onBlur={() => draft.trim() && add(draft)}
          placeholder={value.length ? '' : placeholder}
          className="flex-1 min-w-[140px] bg-transparent text-sm text-text-primary placeholder:text-text-tertiary px-1.5 py-1 focus:outline-none"
        />
        {unused.length > 0 && <datalist id={listId}>{unused.map((s) => <option key={s} value={s} />)}</datalist>}
      </div>
      {help && <p className="text-xs text-text-secondary mt-1.5">{help}</p>}
    </div>
  )
}

/** Sticky dirty-state bar. Rendered only when `dirty`. */
export function SaveBar({ dirty, saving, onSave, onDiscard, disabled, savedAt }) {
  if (!dirty) {
    return savedAt ? (
      <p role="status" className="text-xs text-success flex items-center gap-1 mt-4"><CheckCircle2 size={12} aria-hidden="true" /> Saved</p>
    ) : null
  }
  return (
    <div role="region" aria-label="Unsaved changes" className="sticky bottom-4 z-10 mt-6 flex items-center justify-between gap-3 px-4 py-3 rounded-lg bg-surface border border-border shadow-md">
      <p className="text-sm text-text-primary">You have unsaved changes</p>
      <div className="flex items-center gap-2">
        <button type="button" onClick={onDiscard} disabled={saving} className={BTN_SECONDARY}>Discard</button>
        <button type="button" onClick={onSave} disabled={saving || disabled} className={BTN_PRIMARY}>
          {saving && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
          {saving ? 'Saving…' : 'Save changes'}
        </button>
      </div>
    </div>
  )
}

/**
 * Secret (API key / password). Never renders the stored value: shows the masked
 * preview from the API ("••••abcd") with Replace / Remove / Test.
 */
export function SecretField({ label, configured, preview, placeholder, onSave, onRemove, onTest, help }) {
  const id = useId()
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(null)
  const [testResult, setTestResult] = useState(null)

  useEffect(() => { if (!configured) setEditing(false) }, [configured])

  async function run(kind, fn) {
    setBusy(kind)
    try { await fn() } finally { setBusy(null) }
  }

  const showInput = editing || !configured
  return (
    <div>
      <label htmlFor={id} className="block text-[13px] font-medium text-text-secondary mb-1.5">{label}</label>
      {!showInput ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-surface-2 border border-border text-sm text-text-primary">
            <KeyRound size={14} aria-hidden="true" className="text-success" />
            Configured <span className="font-mono text-text-secondary">{preview || '••••'}</span>
          </span>
          <button type="button" className={BTN_SECONDARY} onClick={() => { setEditing(true); setDraft('') }}>Replace</button>
          {onRemove && (
            <button
              type="button"
              className={BTN_DANGER}
              disabled={busy !== null}
              onClick={() => { if (window.confirm(`Remove the saved ${label.toLowerCase()}?`)) run('remove', onRemove) }}
            >
              {busy === 'remove' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} aria-hidden="true" />}
              Remove
            </button>
          )}
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <input
            id={id}
            type="password"
            autoComplete="new-password"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={placeholder}
            className={`${INPUT} border-border font-mono flex-1 min-w-[220px]`}
          />
          <button
            type="button"
            className={BTN_PRIMARY}
            disabled={!draft.trim() || busy !== null}
            onClick={() => run('save', async () => { await onSave(draft.trim()); setDraft(''); setEditing(false) })}
          >
            {busy === 'save' && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
            Save
          </button>
          {configured && <button type="button" className={BTN_SECONDARY} onClick={() => { setEditing(false); setDraft('') }}>Cancel</button>}
        </div>
      )}
      {help && <p className="text-xs text-text-secondary mt-1.5">{help}</p>}
      {onTest && configured && !showInput && (
        <div className="mt-3 flex items-center gap-3">
          <button
            type="button"
            className={BTN_SECONDARY}
            disabled={busy !== null}
            onClick={() => run('test', async () => { setTestResult(null); setTestResult(await onTest()) })}
          >
            {busy === 'test' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Send size={14} aria-hidden="true" />}
            Test connection
          </button>
          {testResult && (
            <span role="status" className={`text-xs flex items-center gap-1 ${testResult.ok ? 'text-success' : testResult.unavailable ? 'text-text-secondary' : 'text-danger'}`}>
              {testResult.ok ? <CheckCircle2 size={12} aria-hidden="true" /> : <AlertCircle size={12} aria-hidden="true" />}
              {testResult.message}
            </span>
          )}
        </div>
      )}
    </div>
  )
}

export function ComingSoon({ title, description, icon: Icon }) {
  return (
    <div className="bg-surface border border-[var(--card-border)] shadow-[var(--card-shadow)] rounded-lg px-8 py-14 text-center flex flex-col items-center">
      {Icon && <Icon size={16} aria-hidden="true" className="text-text-tertiary mb-2" />}
      <p className="text-text-primary font-medium mb-1">{title}</p>
      <Badge className="mb-2">Coming soon</Badge>
      {description && <p className="text-text-secondary text-sm max-w-md">{description}</p>}
    </div>
  )
}
