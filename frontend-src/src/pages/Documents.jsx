import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { FileText, Plus, Upload, Download, Trash2, Files } from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import PageHeader from '../components/ui/PageHeader'
import Button, { buttonClass } from '../components/ui/Button'
import Badge from '../components/ui/Badge'
import { cardClass } from '../components/ui/Card'
import { Skeleton, EmptyState, ErrorState } from '../components/ui/States'

// Documents (design frame 09): resume versions as cards, other files as a table.

const KIND_LABEL = { cover_letter: 'Cover letter', offer_letter: 'Offer letter', other: 'Other', resume: 'Resume' }
const SOURCE_LABEL = { generated: 'Generated', uploaded: 'Uploaded', variant: 'Variant' }

function fmtDate(s) {
  if (!s) return null
  const d = new Date(s.replace(' ', 'T') + (s.includes('Z') || s.includes('+') ? '' : 'Z'))
  return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

function ResumeCard({ doc, onDownload, onDelete }) {
  const deletable = typeof doc.id === 'number'
  return (
    <li className={cardClass('flex flex-col gap-3')}>
      <div className="flex items-start gap-2.5">
        <FileText size={16} aria-hidden="true" className="text-text-secondary mt-0.5 shrink-0" />
        <div className="min-w-0 flex-1">
          <h3 className="text-[15px] leading-[22px] font-semibold text-text-primary truncate">{doc.name}</h3>
          <p className="text-[13px] text-text-secondary truncate">{doc.role || 'No target role'}</p>
        </div>
        <Badge>{SOURCE_LABEL[doc.source] || doc.source}</Badge>
      </div>
      <dl className="grid grid-cols-3 gap-2 text-[13px]">
        <div><dt className="text-text-tertiary">Created</dt><dd className="text-text-primary tabular-nums">{fmtDate(doc.created_at) || '—'}</dd></div>
        <div><dt className="text-text-tertiary">Applications</dt><dd className="text-text-primary tabular-nums">{doc.applications ?? '—'}</dd></div>
        <div><dt className="text-text-tertiary">Reply rate</dt><dd className="text-text-primary tabular-nums">{doc.reply_rate == null ? '—' : `${doc.reply_rate}%`}</dd></div>
      </dl>
      {(doc.downloadable || deletable) && (
        <div className="flex gap-2 pt-1 border-t border-border-subtle">
          {doc.downloadable && <Button size="sm" variant="ghost" icon={Download} onClick={() => onDownload(doc)}>Download</Button>}
          {deletable && <Button size="sm" variant="destructive" icon={Trash2} onClick={() => onDelete(doc)}>Delete</Button>}
        </div>
      )}
    </li>
  )
}

export default function Documents() {
  const { toast } = useToast()
  const fileRef = useRef(null)
  const [state, setState] = useState({ loading: true, error: null, resumes: [], others: [] })
  const [kind, setKind] = useState('cover_letter')
  const [uploading, setUploading] = useState(false)

  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: null }))
    try {
      const r = await api.getDocuments()
      setState({ loading: false, error: null, resumes: r.resumes || [], others: r.others || [] })
    } catch (e) {
      setState({ loading: false, error: e.message || 'Request failed', resumes: [], others: [] })
    }
  }, [])
  useEffect(() => { load() }, [load])

  const onDownload = async (doc) => {
    try {
      await api.downloadDocument(doc.id, doc.source === 'generated' ? `${doc.name.replace(/\s+/g, '_')}.tex` : doc.name)
    } catch (e) {
      toast({ type: 'error', title: "Couldn't download", description: e.message })
    }
  }
  const onDelete = async (doc) => {
    if (!window.confirm(`Delete "${doc.name}"? This can't be undone.`)) return
    try {
      await api.deleteDocument(doc.id)
      toast({ type: 'success', title: 'Document deleted' })
      load()
    } catch (e) {
      toast({ type: 'error', title: "Couldn't delete", description: e.message })
    }
  }
  const onUpload = async (e) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUploading(true)
    try {
      await api.uploadDocument(file, kind)
      toast({ type: 'success', title: `Uploaded ${file.name}` })
      load()
    } catch (err) {
      toast({ type: 'error', title: 'Upload failed', description: err.message })
    } finally {
      setUploading(false)
    }
  }

  return (
    <div className="flex flex-col min-h-full">
      <PageHeader title="Documents" purpose="Resume versions and the files that go with your applications."
        actions={<Link to="/resume-builder" className={buttonClass({ variant: 'primary' })}><Plus size={16} aria-hidden="true" />New tailored version</Link>} />

      <div className="px-8 py-6 flex flex-col gap-6">
        <section aria-labelledby="resumes-h" aria-busy={state.loading || undefined}>
          <h2 id="resumes-h" className="text-lg leading-[26px] font-semibold text-text-primary mb-3">Resume versions</h2>
          {state.loading ? <Skeleton rows={2} height={120} label="Loading documents…" />
            : state.error ? <ErrorState title="Couldn't load documents" description={state.error} onRetry={load} />
            : state.resumes.length === 0 ? (
              <EmptyState icon={FileText} title="No resume versions yet"
                description="Generate a version tailored to a role in Resume Builder, or upload your main resume in Settings."
                action={{ label: 'Upload in Settings', to: '/settings' }} />
            ) : (
              <ul className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {state.resumes.map((d) => <ResumeCard key={d.id} doc={d} onDownload={onDownload} onDelete={onDelete} />)}
              </ul>
            )}
          {!state.loading && !state.error && state.resumes.length > 0 && (
            <p className="text-xs text-text-tertiary mt-2">Applications and reply rate count only applications this file is attached to.</p>
          )}
        </section>

        <section aria-labelledby="other-h">
          <div className="flex items-end justify-between gap-3 mb-3">
            <h2 id="other-h" className="text-lg leading-[26px] font-semibold text-text-primary">Other documents</h2>
            <div className="flex items-center gap-2">
              <label htmlFor="doc-kind" className="text-[13px] font-medium text-text-secondary">Type</label>
              <select id="doc-kind" value={kind} onChange={(e) => setKind(e.target.value)}
                className="h-8 px-2 bg-surface border border-border rounded-md text-sm text-text-primary focus:outline-none focus:border-accent focus:shadow-[0_0_0_3px_var(--focus-ring)]">
                <option value="cover_letter">Cover letter</option>
                <option value="offer_letter">Offer letter</option>
                <option value="other">Other</option>
              </select>
              <input ref={fileRef} type="file" className="sr-only" tabIndex={-1} aria-hidden="true"
                accept=".pdf,.doc,.docx,.txt,.md,.tex,.rtf,.odt" onChange={onUpload} />
              <Button icon={Upload} loading={uploading} onClick={() => fileRef.current?.click()}>Upload</Button>
            </div>
          </div>
          <div className={cardClass('overflow-hidden', false)}>
            {state.loading ? <div className="p-5"><Skeleton rows={3} /></div>
              : state.error ? null
              : state.others.length === 0 ? (
                <EmptyState icon={Files} title="No other documents"
                  description="Upload cover letters or offer letters to keep them with your applications." />
              ) : (
                <table className="w-full text-[13px]">
                  <thead>
                    <tr className="bg-surface-2 text-left">
                      <th scope="col" className="h-9 px-4 text-xs font-medium text-text-secondary">Name</th>
                      <th scope="col" className="h-9 px-4 text-xs font-medium text-text-secondary">Type</th>
                      <th scope="col" className="h-9 px-4 text-xs font-medium text-text-secondary">Added</th>
                      <th scope="col" className="h-9 px-4 text-xs font-medium text-text-secondary"><span className="sr-only">Actions</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle">
                    {state.others.map((d) => (
                      <tr key={d.id} className="h-11 hover:bg-surface-2">
                        <td className="px-4 text-text-primary font-medium truncate max-w-xs">{d.name}</td>
                        <td className="px-4"><Badge>{KIND_LABEL[d.kind] || d.kind}</Badge></td>
                        <td className="px-4 text-text-secondary tabular-nums">{fmtDate(d.created_at)}</td>
                        <td className="px-4 text-right whitespace-nowrap">
                          <Button size="sm" variant="ghost" icon={Download} onClick={() => onDownload(d)} aria-label={`Download ${d.name}`} />
                          <Button size="sm" variant="destructive" icon={Trash2} onClick={() => onDelete(d)} aria-label={`Delete ${d.name}`} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
          </div>
        </section>
      </div>
    </div>
  )
}
