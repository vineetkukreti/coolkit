import { useState } from 'react'
import { Bell, CreditCard, Shield, Download, Loader2 } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, SectionHeader, ComingSoon, BTN_SECONDARY } from './ui'

export function NotificationsSection() {
  return (
    <>
      <SectionHeader title="Notifications" description="How coolkit tells you about replies, follow-ups and new matches." />
      <ComingSoon icon={Bell} title="Notification preferences" description="For now, replies and follow-ups due show on Today and in Inbox." />
    </>
  )
}

export function PlanSection() {
  return (
    <>
      <SectionHeader title="Plan & billing" />
      <ComingSoon icon={CreditCard} title="Plans and billing" description="Usage limits, upgrades and invoices will appear here." />
    </>
  )
}

function csvCell(v) {
  const s = String(v ?? '')
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

export function PrivacySection() {
  const { toast } = useToast()
  const [busy, setBusy] = useState(false)

  async function exportCsv() {
    setBusy(true)
    try {
      const data = await api.getApplications()
      const apps = data?.applications || []
      const rows = [['Status', 'Title', 'Company', 'Location', 'Platform', 'Date', 'URL']]
      apps.forEach((a) => rows.push([a.status, a.job_title, a.company, a.location, a.platform, a.applied_at, a.job_url]))
      const blob = new Blob([rows.map((r) => r.map(csvCell).join(',')).join('\n')], { type: 'text/csv' })
      const url = URL.createObjectURL(blob)
      const el = document.createElement('a')
      el.href = url; el.download = 'applications.csv'; el.click()
      URL.revokeObjectURL(url)
      toast({ title: 'Export ready', description: `${apps.length} applications exported`, type: 'success' })
    } catch (e) {
      toast({ title: 'Export failed', description: e.message, type: 'error' })
    } finally { setBusy(false) }
  }

  return (
    <>
      <SectionHeader title="Privacy & data" description="Your data, your copy." />
      <div className="space-y-6">
        <Card title="Export" icon={Download}>
          <p className="text-sm text-text-secondary mb-4">Download every application you've tracked as a CSV file.</p>
          <button type="button" className={BTN_SECONDARY} onClick={exportCsv} disabled={busy}>
            {busy ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Download size={14} aria-hidden="true" />} Export applications (CSV)
          </button>
        </Card>
        <ComingSoon icon={Shield} title="Full export and account deletion" description="Download everything or permanently delete your account and data." />
      </div>
    </>
  )
}
