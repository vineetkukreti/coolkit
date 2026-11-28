import { useEffect, useState } from 'react'
import { Server, Inbox } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, SectionHeader, TextField, SaveBar, SecretField, StatusPill } from './ui'
import useDirtyForm from './useDirtyForm'

const EMPTY = { smtp_host: '', smtp_port: 587, smtp_user: '', from_email: '', from_name: '' }
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export default function EmailSection({ smtp, imap, onDirtyChange, onSecretChanged }) {
  const { toast } = useToast()
  const initial = smtp ? {
    smtp_host: smtp.smtp_host || '', smtp_port: smtp.smtp_port || 587, smtp_user: smtp.smtp_user || '',
    from_email: smtp.from_email || '', from_name: smtp.from_name || '',
  } : EMPTY
  const form = useDirtyForm(initial, onDirtyChange)
  const { reset } = form
  const [errors, setErrors] = useState({})
  const [saving, setSaving] = useState(false)
  const [passwordSet, setPasswordSet] = useState(!!smtp?.smtp_password_set)
  const v = form.value

  useEffect(() => { if (smtp) { reset({ smtp_host: smtp.smtp_host || '', smtp_port: smtp.smtp_port || 587, smtp_user: smtp.smtp_user || '', from_email: smtp.from_email || '', from_name: smtp.from_name || '' }); setPasswordSet(!!smtp.smtp_password_set) } }, [smtp, reset])

  function validate() {
    const e = {}
    if (!v.smtp_host.trim()) e.smtp_host = 'SMTP host is required'
    const port = Number(v.smtp_port)
    if (!Number.isInteger(port) || port < 1 || port > 65535) e.smtp_port = 'Port must be 1–65535'
    if (v.from_email && !EMAIL_RE.test(v.from_email)) e.from_email = 'Enter a valid email address'
    return e
  }
  const blur = () => setErrors(validate())
  const f = (k) => ({ value: v[k], onChange: (x) => form.set(k, x) })

  async function post(password = '') {
    await api.saveSMTP({ ...v, smtp_port: Number(v.smtp_port), smtp_password: password })
  }

  async function save() {
    const e = validate()
    setErrors(e)
    if (Object.keys(e).length) { toast({ title: 'Check the highlighted fields', type: 'error' }); return }
    setSaving(true)
    try {
      await post()
      form.markSaved({ ...v, smtp_port: Number(v.smtp_port) })
      toast({ title: 'Email settings saved', type: 'success' })
    } catch (err) {
      toast({ title: 'Could not save email settings', description: err.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  async function savePassword(pw) {
    const e = validate()
    setErrors(e)
    if (Object.keys(e).length) { toast({ title: 'Fill in the server details first', type: 'error' }); throw new Error('invalid') }
    try {
      await post(pw)
      form.markSaved({ ...v, smtp_port: Number(v.smtp_port) })
      setPasswordSet(true)
      onSecretChanged?.()
      toast({ title: 'Mailbox password saved', type: 'success' })
    } catch (err) {
      toast({ title: 'Could not save password', description: err.message, type: 'error' })
      throw err
    }
  }

  async function test() {
    if (form.dirty) return { ok: false, message: 'Save your changes before testing.' }
    try {
      const r = await api.testEmail()
      return { ok: true, message: r.message || 'Test email sent.' }
    } catch (err) {
      return { ok: false, message: err.message || 'Connection failed. Check host, port, username and app password.' }
    }
  }

  return (
    <>
      <SectionHeader title="Email & sending" description="The mailbox coolkit sends outreach from. Nothing is sent without your review." />
      <div className="space-y-6">
        <Card title="Outgoing mail (SMTP)" icon={Server} badge={<StatusPill ok={passwordSet} okText="Connected" badText="Not connected" />}>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <TextField label="SMTP host" required mono {...f('smtp_host')} onBlur={blur} error={errors.smtp_host} placeholder="smtp.yourprovider.com" />
            <TextField label="Port" required type="number" mono {...f('smtp_port')} onBlur={blur} error={errors.smtp_port} help="Usually 587 (STARTTLS) or 465 (SSL)." />
            <TextField label="Username" autoComplete="username" {...f('smtp_user')} placeholder="you@example.com" />
            <TextField label="From email" type="email" autoComplete="email" {...f('from_email')} onBlur={blur} error={errors.from_email} placeholder="you@example.com" />
            <TextField label="From name" autoComplete="name" {...f('from_name')} placeholder="Name recipients will see" />
          </div>
          <div className="mt-5 pt-5 border-t border-border">
            <SecretField
              label="App password"
              configured={passwordSet}
              preview="••••"
              placeholder="Paste an app password"
              onSave={savePassword}
              onTest={test}
              help="Use an app-specific password from your email provider, not your normal login password. Gmail: Google Account › Security › App passwords."
            />
          </div>
        </Card>

        <Card title="Reply tracking (IMAP)" icon={Inbox} badge={<StatusPill ok={!!imap?.imap_configured} okText="On" badText="Off" />}>
          <p className="text-sm text-text-secondary">
            {imap?.imap_configured
              ? `Watching ${imap.imap_host || 'your inbox'} for replies to your outreach.`
              : 'Reply tracking uses the same mailbox credentials. It turns on automatically once your provider allows IMAP access.'}
          </p>
        </Card>
      </div>
      <SaveBar dirty={form.dirty} saving={saving} onSave={save} onDiscard={() => { form.discard(); setErrors({}) }} savedAt={form.savedAt} />
    </>
  )
}
