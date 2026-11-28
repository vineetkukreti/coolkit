import { useEffect, useRef, useState } from 'react'
import { FileText, CheckCircle2, AlertCircle, Upload, Loader2, Send } from 'lucide-react'
import { api } from '../../lib/api'
import { Card, INPUT, BTN_SECONDARY, BTN_PRIMARY } from './ui'
import { Skeleton, ErrorState } from '../ui/States'

export function ResumeCard({ toast }) {
  const [status, setStatus] = useState(null)
  const [err, setErr] = useState('')
  const [uploading, setUploading] = useState(false)
  const fileRef = useRef(null)

  const load = () => { setErr(''); api.getResumeStatus().then(setStatus).catch((e) => setErr(e.message)) }
  useEffect(load, [])

  async function onFile(file) {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.pdf')) { toast({ title: 'Only PDF files are supported', type: 'error' }); return }
    setUploading(true)
    try {
      await api.uploadResume(file)
      toast({ title: 'Resume uploaded', type: 'success' })
      load()
    } catch (e) {
      toast({ title: 'Upload failed', description: e.message, type: 'error' })
    } finally {
      setUploading(false)
    }
  }

  return (
    <Card title="Resume" icon={FileText}>
      {err ? <ErrorState title="Couldn't check your resume" description={err} onRetry={load} />
        : !status ? <Skeleton rows={1} height={52} label="Checking resume…" />
          : (
            <div className="flex flex-wrap items-center gap-4">
              {status.exists
                ? <CheckCircle2 size={18} aria-hidden="true" className="text-success" />
                : <AlertCircle size={18} aria-hidden="true" className="text-warning" />}
              <div className="flex-1 min-w-0">
                <p className="text-sm text-text-primary font-medium">{status.exists ? 'Resume uploaded' : 'No resume yet'}</p>
                <p className="text-xs text-text-secondary">
                  {status.exists ? `${status.filename || 'resume.pdf'}${status.size_kb ? ` · ${Number(status.size_kb).toFixed(0)} KB` : ''}` : 'Upload a PDF so we can apply and tailor outreach for you.'}
                </p>
              </div>
              <input ref={fileRef} type="file" accept=".pdf,application/pdf" className="sr-only" onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = '' }} />
              <button type="button" className={status.exists ? BTN_SECONDARY : BTN_PRIMARY} disabled={uploading} onClick={() => fileRef.current?.click()}>
                {uploading ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Upload size={14} aria-hidden="true" />}
                {status.exists ? 'Replace' : 'Upload PDF'}
              </button>
            </div>
          )}
    </Card>
  )
}

export function ResumeVariantsCard({ toast }) {
  const [variants, setVariants] = useState(null)
  const [err, setErr] = useState('')
  const [uploading, setUploading] = useState(null)
  const [testText, setTestText] = useState('')
  const [testResult, setTestResult] = useState(null)
  const [testing, setTesting] = useState(false)

  const load = () => { setErr(''); api.getResumeVariants().then((d) => setVariants(d.variants || [])).catch((e) => setErr(e.message)) }
  useEffect(load, [])

  async function handleUpload(name, file) {
    if (!file || !file.name.toLowerCase().endsWith('.pdf')) { toast({ title: 'Only PDF files are supported', type: 'error' }); return }
    setUploading(name)
    try {
      const res = await api.uploadVariantResume(name, file)
      toast({ title: 'Resume uploaded', description: `${res.filename} set for "${name}"`, type: 'success' })
      load()
    } catch (e) {
      toast({ title: 'Upload failed', description: e.message, type: 'error' })
    } finally {
      setUploading(null)
    }
  }

  async function testSelection() {
    if (!testText.trim()) return
    setTesting(true)
    try { setTestResult(await api.testResumeSelection({ role: testText, content: testText })) }
    catch (e) { toast({ title: 'Test failed', description: e.message, type: 'error' }) }
    finally { setTesting(false) }
  }

  return (
    <Card
      title="Resume variants"
      icon={FileText}
      badge={variants && <span className="text-xs text-text-secondary">{variants.filter((v) => v.exists).length}/{variants.length} uploaded</span>}
    >
      <p className="text-xs text-text-secondary mb-4">Optional. Different resumes for different kinds of roles; the best match is picked per job.</p>
      {err ? <ErrorState title="Couldn't load resume variants" description={err} onRetry={load} />
        : !variants ? <Skeleton rows={3} height={56} label="Loading variants…" />
          : variants.length === 0 ? <p className="text-sm text-text-secondary">No variants configured. Your main resume is used for every job.</p>
            : (
              <div className="space-y-2">
                {variants.map((v) => (
                  <div key={v.name} className="flex items-center gap-3 p-3 rounded-lg bg-surface-2 border border-border">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-text-primary font-medium">{v.name}</p>
                      {v.description && <p className="text-xs text-text-secondary truncate">{v.description}</p>}
                    </div>
                    <span className={`inline-flex items-center gap-1 text-xs ${v.exists ? 'text-success' : 'text-warning'}`}>
                      {v.exists ? <CheckCircle2 size={12} aria-hidden="true" /> : <AlertCircle size={12} aria-hidden="true" />}
                      {v.exists ? `${v.size_kb} KB` : 'Missing'}
                    </span>
                    <label className={`${BTN_SECONDARY} cursor-pointer !py-1.5 text-xs`}>
                      {uploading === v.name ? <Loader2 size={12} className="animate-spin" aria-hidden="true" /> : <Upload size={12} aria-hidden="true" />}
                      {v.exists ? 'Replace' : 'Upload'}
                      <input type="file" accept=".pdf" className="sr-only" onChange={(e) => { handleUpload(v.name, e.target.files?.[0]); e.target.value = '' }} />
                    </label>
                  </div>
                ))}
                <div className="pt-3 mt-3 border-t border-border">
                  <label htmlFor="variant-test" className="block text-xs font-medium text-text-secondary mb-1.5">Try it: which resume would we send?</label>
                  <div className="flex gap-2">
                    <input id="variant-test" value={testText} onChange={(e) => setTestText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && testSelection()} placeholder="Paste a job title or description" className={`${INPUT} border-border flex-1`} />
                    <button type="button" className={BTN_SECONDARY} onClick={testSelection} disabled={testing || !testText.trim()}>
                      {testing ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Send size={14} aria-hidden="true" />} Test
                    </button>
                  </div>
                  {testResult && <p role="status" className="text-xs text-text-primary mt-2">Selected: <strong>{testResult.selected}</strong></p>}
                </div>
              </div>
            )}
    </Card>
  )
}
