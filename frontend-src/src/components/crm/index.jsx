import { useEffect, useRef, useState } from 'react'
import {
  X, ArrowRightLeft, StickyNote, Phone, CheckSquare, CalendarClock, UserPlus, UserCog, Link2, Mail, Activity as ActivityIcon,
} from 'lucide-react'
import { Button, Input } from '../ui'
import { FOCUS_RING } from '../ui/Button'

export const RELATIONSHIPS = [
  { key: 'recruiter', label: 'Recruiter' },
  { key: 'hiring_manager', label: 'Hiring manager' },
  { key: 'referral', label: 'Referral' },
  { key: 'peer', label: 'Peer' },
]
export const relationshipLabel = (k) => RELATIONSHIPS.find((r) => r.key === k)?.label || k || '—'

/** Parse a stored timestamp ("YYYY-MM-DD HH:MM:SS" UTC, or local ISO) into a Date. */
export function toDate(v, { utc = false } = {}) {
  if (!v) return null
  const s = String(v)
  const iso = s.includes('T') ? s : s.replace(' ', 'T') + (utc ? 'Z' : '')
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? null : d
}

export function fmtDate(v, opts = {}) {
  const d = toDate(v, opts)
  return d ? d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: opts.year ? 'numeric' : undefined }) : '—'
}

export function fmtDateTime(v, opts = {}) {
  const d = toDate(v, opts)
  return d ? d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : ''
}

export function isOverdue(due) {
  if (!due) return false
  return due.slice(0, 10) < new Date().toISOString().slice(0, 10)
}

/** Toggle chip (DESIGN_SYSTEM §6.3). */
export function Chip({ selected, onClick, children, count }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 h-6 px-2 rounded-md text-xs font-medium ${FOCUS_RING} ${
        selected ? 'bg-accent-subtle text-text-primary' : 'bg-surface-2 text-text-secondary hover:text-text-primary'
      }`}
    >
      {children}
      {count != null && <span className="tabular-nums">{count}</span>}
    </button>
  )
}

/** Right-side drawer with focus management and Escape to close. */
export function Drawer({ open, title, onClose, children, width = 'w-[420px]' }) {
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement
    ref.current?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); prev?.focus?.() }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end">
      <div className="absolute inset-0 bg-black/30" onClick={onClose} aria-hidden="true" />
      <aside
        ref={ref}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={`relative ${width} max-w-full h-full bg-surface border-l border-border shadow-lg flex flex-col outline-none`}
      >
        <div className="flex items-center justify-between gap-3 px-5 h-14 border-b border-border-subtle shrink-0">
          <h2 className="text-lg font-semibold text-text-primary truncate">{title}</h2>
          <Button variant="ghost" icon={X} aria-label="Close" onClick={onClose} />
        </div>
        <div className="flex-1 overflow-y-auto">{children}</div>
      </aside>
    </div>
  )
}

/** Centered modal for small forms. */
export function Modal({ open, title, onClose, children }) {
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement
    ref.current?.querySelector('input,select,textarea,button')?.focus()
    const onKey = (e) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('keydown', onKey); prev?.focus?.() }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} aria-hidden="true" />
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title}
        className="relative w-full max-w-lg bg-surface rounded-xl shadow-lg border border-border">
        <div className="flex items-center justify-between px-5 h-14 border-b border-border-subtle">
          <h2 className="text-lg font-semibold text-text-primary">{title}</h2>
          <Button variant="ghost" icon={X} aria-label="Close" onClick={onClose} />
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

const ACTIVITY_ICONS = {
  stage_change: ArrowRightLeft, note: StickyNote, call: Phone,
  task_created: CheckSquare, task_completed: CheckSquare, task_reopened: CheckSquare, task_updated: CheckSquare, task_deleted: CheckSquare,
  interview_scheduled: CalendarClock, interview_updated: CalendarClock, interview_completed: CalendarClock,
  interview_cancelled: CalendarClock, interview_deleted: CalendarClock, interview_prep_generated: CalendarClock, interview_prep_updated: CalendarClock,
  contact_created: UserPlus, contact_imported: UserPlus, contact_updated: UserCog, contact_linked: Link2, contact_unlinked: Link2,
  interaction_email: Mail, interaction_call: Phone,
}

/** Activity timeline: rows separated by subtle dividers (no nested cards). */
export function ActivityList({ items, empty = 'No activity yet.' }) {
  if (!items?.length) return <p className="text-sm text-text-secondary py-6 text-center">{empty}</p>
  return (
    <ol className="divide-y divide-border-subtle">
      {items.map((a) => {
        const Icon = ACTIVITY_ICONS[a.type] || ACTIVITY_ICONS[a.event_type] || ActivityIcon
        return (
          <li key={a.key || `${a.type}-${a.id}`} className="flex gap-3 py-3">
            <span className="mt-0.5 w-7 h-7 rounded-full bg-surface-2 flex items-center justify-center shrink-0" aria-hidden="true">
              <Icon size={14} className="text-text-secondary" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-sm font-medium text-text-primary">{a.title}</p>
                <time className="text-xs text-text-tertiary shrink-0 tabular-nums">{fmtDateTime(a.created_at, { utc: true })}</time>
              </div>
              {a.detail && <p className="text-[13px] text-text-secondary mt-0.5 whitespace-pre-wrap break-words">{a.detail}</p>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/** Inline add-task form. Keeps input on error, prevents double submit. */
export function AddTaskForm({ onSubmit, onCancel, submitLabel = 'Add task', autoFocus = true }) {
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const submit = async (e) => {
    e.preventDefault()
    if (!title.trim()) { setError('Give the task a title'); return }
    setBusy(true); setError('')
    try {
      await onSubmit({ title: title.trim(), due: due || null })
      setTitle(''); setDue('')
    } catch (err) {
      setError(err.message || 'Could not add the task')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <div className="flex gap-3 items-start">
        <Input label="Task" value={title} autoFocus={autoFocus} wrapperClassName="flex-1"
          onChange={(e) => { setTitle(e.target.value); setError('') }} error={error} placeholder="e.g. Send follow-up" />
        <Input label="Due" type="date" value={due} onChange={(e) => setDue(e.target.value)} wrapperClassName="w-40" />
      </div>
      <div className="flex gap-2 justify-end">
        {onCancel && <Button variant="ghost" onClick={onCancel}>Cancel</Button>}
        <Button type="submit" loading={busy}>{submitLabel}</Button>
      </div>
    </form>
  )
}

/** Checkbox task row. */
export function TaskRow({ task, onToggle, onDelete, showLead = false }) {
  const overdue = !task.done && isOverdue(task.due)
  return (
    <li className="flex items-start gap-3 py-2.5">
      <input
        type="checkbox"
        checked={!!task.done}
        onChange={() => onToggle(task)}
        aria-label={`Mark "${task.title}" ${task.done ? 'not done' : 'done'}`}
        className="mt-0.5 w-4 h-4 accent-[var(--accent)] cursor-pointer"
      />
      <div className="min-w-0 flex-1">
        <p className={`text-sm ${task.done ? 'line-through text-text-tertiary' : 'text-text-primary'}`}>{task.title}</p>
        <p className="text-xs text-text-tertiary tabular-nums">
          {task.due ? <span className={overdue ? 'text-danger' : ''}>{overdue ? 'Overdue · ' : 'Due '}{fmtDate(task.due)}</span> : 'No due date'}
          {showLead && task.lead_company ? ` · ${task.lead_company}` : ''}
        </p>
      </div>
      {onDelete && (
        <Button variant="ghost" size="sm" icon={X} aria-label={`Delete task ${task.title}`} onClick={() => onDelete(task)} />
      )}
    </li>
  )
}
