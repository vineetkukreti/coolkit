import { useEffect, useState } from 'react'
import { PlugZap, Save } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Badge, Button, Card, Input, Select } from '../ui'

export default function SocialSettingsCard({ settings, publishBlocker, onSaved }) {
  const { toast } = useToast()
  const [form, setForm] = useState(null)
  const [newToken, setNewToken] = useState('')
  const [replacing, setReplacing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState(null)

  useEffect(() => {
    setForm({
      ig_user_id: settings.ig_user_id || '',
      public_media_base_url: settings.public_media_base_url || '',
      github_username: settings.github_username || '',
      auto_draft_enabled: !!settings.auto_draft_enabled,
      auto_draft_per_week: settings.auto_draft_per_week || 2,
      auto_draft_kind: settings.auto_draft_kind || 'carousel',
    })
  }, [settings])

  if (!form) return null
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }))
  const urlErr = form.public_media_base_url && !form.public_media_base_url.startsWith('https://') ? 'Must start with https://' : ''
  const idErr = form.ig_user_id && !/^\d+$/.test(form.ig_user_id) ? 'Numeric account ID, not your @handle' : ''
  const dirty = newToken || Object.keys(form).some((k) => String(form[k]) !== String(settings[k] ?? ''))

  async function save() {
    setSaving(true)
    try {
      const body = { ...form, auto_draft_per_week: Number(form.auto_draft_per_week) }
      if (newToken) body.ig_token = newToken
      const r = await api.saveSocialSettings(body)
      setNewToken(''); setReplacing(false); setTestResult(null)
      toast({ title: 'Social settings saved', type: 'success' })
      onSaved(r.settings)
    } catch (e) {
      toast({ title: 'Could not save settings', description: e.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  async function test() {
    setTesting(true); setTestResult(null)
    try {
      const r = await api.testSocialConnection()
      setTestResult({ ok: true, message: r.message })
      onSaved({ ...settings, ig_username: r.username })
    } catch (e) {
      setTestResult({ ok: false, message: e.message })
    } finally {
      setTesting(false)
    }
  }

  return (
    <Card title="Instagram connection" action={settings.ig_username ? <Badge tone="success">@{settings.ig_username}</Badge> : <Badge>Not connected</Badge>}>
      {publishBlocker && <p role="status" className="text-sm text-warning mb-4">{publishBlocker}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Input label="Instagram user ID" value={form.ig_user_id} onChange={set('ig_user_id')} error={idErr} inputMode="numeric"
          help="The IG Business/Creator account ID (e.g. 1784…), from Graph API Explorer: me/accounts → instagram_business_account." />
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] font-medium text-text-secondary">Long-lived access token</span>
          {settings.ig_token_set && !replacing ? (
            <div className="flex items-center gap-2 h-9">
              <span className="text-sm font-mono text-text-primary">Configured {settings.ig_token_masked}</span>
              <Button size="sm" variant="ghost" onClick={() => setReplacing(true)}>Replace</Button>
            </div>
          ) : (
            <Input type="password" autoComplete="off" value={newToken} onChange={(e) => setNewToken(e.target.value)}
              placeholder="Paste token" help="Stored encrypted; never shown again. Long-lived tokens last about 60 days." />
          )}
        </div>
        <Input label="Public media base URL" value={form.public_media_base_url} onChange={set('public_media_base_url')} error={urlErr}
          placeholder="https://coolkit.example.com"
          help="An https:// address where this server is reachable from the internet (reverse proxy or tunnel). Instagram downloads approved media from it." />
        <Input label="GitHub username" value={form.github_username} onChange={set('github_username')} placeholder="octocat"
          help="Public repos only; no token needed." />
      </div>

      <fieldset className="mt-5 border-t border-border-subtle pt-4">
        <legend className="text-[13px] font-medium text-text-secondary">Auto-draft cadence</legend>
        <label className="flex items-center gap-2 text-sm text-text-primary mt-2">
          <input type="checkbox" checked={form.auto_draft_enabled} onChange={set('auto_draft_enabled')} />
          Write drafts automatically from my projects and GitHub repos
        </label>
        <div className="grid gap-4 sm:grid-cols-2 mt-3">
          <Select label="Drafts per week" value={form.auto_draft_per_week} onChange={set('auto_draft_per_week')} disabled={!form.auto_draft_enabled}>
            {[1, 2, 3, 4, 5, 6, 7].map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
          <Select label="Format" value={form.auto_draft_kind} onChange={set('auto_draft_kind')} disabled={!form.auto_draft_enabled}>
            <option value="carousel">Carousel</option>
            <option value="image">Single image</option>
            <option value="reel" disabled={!settings.ffmpeg_available}>Reel</option>
          </Select>
        </div>
        <p className="text-xs text-text-tertiary mt-2">Auto-drafts are never published on their own. You still approve or schedule each one.</p>
      </fieldset>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <Button icon={Save} onClick={save} loading={saving} disabled={!dirty || saving || !!urlErr || !!idErr}>Save</Button>
        <Button variant="ghost" icon={PlugZap} onClick={test} loading={testing} disabled={testing || !settings.ig_token_set || !settings.ig_user_id}>Test connection</Button>
        {testResult && (
          <span role="status" className={`text-sm ${testResult.ok ? 'text-success' : 'text-danger'}`}>{testResult.message}</span>
        )}
      </div>

      <details className="mt-5 text-sm text-text-secondary">
        <summary className="cursor-pointer font-medium text-text-primary">How to set up Instagram publishing</summary>
        <ol className="list-decimal ml-5 mt-2 space-y-1">
          <li>Switch your Instagram account to a Professional account (Creator or Business) and link it to a Facebook Page.</li>
          <li>Create an app at developers.facebook.com and add the Instagram Graph API product.</li>
          <li>Request the permissions <code>instagram_basic</code>, <code>instagram_content_publish</code> and <code>pages_show_list</code> (for your own account, development mode with you as an app role is enough).</li>
          <li>In Graph API Explorer, generate a user token with those permissions, exchange it for a long-lived token, and copy your IG user ID from <code>me/accounts?fields=instagram_business_account</code>.</li>
          <li>Expose this server over HTTPS and enter that address as the public media base URL.</li>
          <li>Save, then Test connection. Renew the token before it expires (about 60 days).</li>
        </ol>
        <p className="mt-2">Instagram allows 25 API-published posts per 24 hours. Graph API version: <span className="font-mono">{settings.graph_version}</span>.</p>
      </details>
    </Card>
  )
}
