import { useState, useEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import {
  LineChart, Brain, Search, Loader2, TrendingUp, TrendingDown, Minus, AlertTriangle, FileCode2, GraduationCap,
  Globe, ExternalLink, Copy, Check, X, RefreshCw,
} from 'lucide-react'
import { api } from '../lib/api'
import { useToast } from '../components/Toast'
import PageTabs, { useTabState } from '../components/PageTabs'
import { Skeleton, EmptyState, ErrorState, primaryBtn, secondaryBtn } from '../components/ui/States'
import SkillsIntelligence from './SkillsIntelligence'

const TABS = [
  { key: 'role', label: 'By role', icon: LineChart },
  { key: 'all', label: 'All scraped jobs', icon: Brain },
]
const CARD = 'bg-surface border border-border rounded-xl p-5'
const INPUT = 'bg-surface-2 border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder-text-tertiary focus:outline-none focus:border-accent'
const H = 'text-sm font-semibold text-text-primary mb-3'
const CUSTOM = '__custom__'
// API-only sources: no logged-in browser needed. They search using the career profile's target roles.
const FRESH_SOURCES = ['jobspy', 'remoteok', 'himalayas', 'remotive']

const STATUS = {
  on_resume: { label: 'On resume', cls: 'bg-success-bg text-success border-success/30' },
  evidence_not_on_resume: { label: 'Evidence, not on resume', cls: 'bg-warning-bg text-warning border-warning/30' },
  missing: { label: 'Missing', cls: 'bg-danger-bg text-danger border-danger/30' },
}

const fmtMoney = (n, cur) => {
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency: cur, maximumFractionDigits: 0 }).format(n)
  } catch {
    return `${cur} ${Math.round(n)}`
  }
}

function Bar({ pct }) {
  return (
    <div className="h-1.5 rounded bg-surface-2 overflow-hidden flex-1">
      <div className="h-full bg-text-secondary" style={{ width: `${Math.min(100, pct)}%` }} />
    </div>
  )
}

function Chip({ status }) {
  const s = STATUS[status]
  return <span className={`text-[10px] px-1.5 py-0.5 rounded border whitespace-nowrap ${s.cls}`}>{s.label}</span>
}

function DistList({ items, labelKey }) {
  if (!items?.length) return <p className="text-xs text-text-tertiary">No data</p>
  return (
    <ul className="space-y-1.5">
      {items.map((x) => (
        <li key={x[labelKey]} className="flex items-center gap-3 text-xs text-text-secondary">
          <span className="w-40 truncate capitalize">{String(x[labelKey]).replace('_', ' ')}</span>
          <Bar pct={x.pct} />
          <span className="w-16 text-right font-mono text-text-secondary">{x.pct}% · {x.count}</span>
        </li>
      ))}
    </ul>
  )
}

function CopyBtn({ text }) {
  const [done, setDone] = useState(false)
  return (
    <button type="button" className={secondaryBtn} onClick={() => { navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500) }}>
      {done ? <Check size={14} /> : <Copy size={14} />} {done ? 'Copied' : 'Copy LaTeX'}
    </button>
  )
}

function RoleView() {
  const { toast } = useToast()
  const [roles, setRoles] = useState(null)
  const [choice, setChoice] = useState('')
  const [custom, setCustom] = useState('')
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [scraping, setScraping] = useState(false)
  const [improve, setImprove] = useState({ busy: false, result: null, error: '' })
  const [plan, setPlan] = useState({ busy: false, result: null, error: '' })
  const [web, setWeb] = useState({ busy: false, result: null, error: '' })
  const reqId = useRef(0)

  useEffect(() => {
    api.getMarketRoles().then((r) => {
      setRoles(r.roles || [])
      if (r.roles?.length) setChoice(r.roles[0])
      else setChoice(CUSTOM)
    }).catch(() => { setRoles([]); setChoice(CUSTOM) })
  }, [])

  const role = (choice === CUSTOM ? custom : choice).trim()

  const analyze = async () => {
    if (!role) return
    const id = ++reqId.current
    setLoading(true); setError(''); setImprove({ busy: false, result: null, error: '' })
    setPlan({ busy: false, result: null, error: '' }); setWeb({ busy: false, result: null, error: '' })
    try {
      const r = await api.getMarketRole(role)
      if (id === reqId.current) setData(r)
    } catch (e) {
      if (id === reqId.current) setError(e.message)
    } finally {
      if (id === reqId.current) setLoading(false)
    }
  }

  useEffect(() => { if (choice && choice !== CUSTOM) analyze() }, [choice]) // eslint-disable-line react-hooks/exhaustive-deps

  const freshScrape = async () => {
    setScraping(true)
    try {
      const r = await api.startScraper({ sources: FRESH_SOURCES, max_posts: 200 })
      toast({ title: r.message || 'Scrape started', description: 'Come back in a few minutes and click Analyze again.', type: 'success' })
    } catch (e) {
      toast({ title: 'Could not start scrape', description: e.message, type: 'error' })
    } finally {
      setScraping(false)
    }
  }

  const runImprove = async () => {
    setImprove({ busy: true, result: null, error: '' })
    try {
      const r = await api.marketImproveResume({ role: data.role })
      setImprove({ busy: false, result: r, error: '' })
      toast({ title: 'Resume regenerated', description: 'Your evidenced skills were emphasised.', type: 'success' })
    } catch (e) {
      setImprove({ busy: false, result: null, error: e.message })
    }
  }

  const runPlan = async (skills) => {
    setPlan({ busy: true, result: null, error: '' })
    try {
      setPlan({ busy: false, result: await api.marketLearningPlan({ role: data.role, skills }), error: '' })
    } catch (e) {
      setPlan({ busy: false, result: null, error: e.message })
    }
  }

  const runWeb = async () => {
    setWeb({ busy: true, result: null, error: '' })
    try {
      setWeb({ busy: false, result: await api.marketWebTrends(data.role), error: '' })
    } catch (e) {
      setWeb({ busy: false, result: null, error: e.message })
    }
  }

  const cov = data?.coverage
  const covBy = Object.fromEntries((cov?.items || []).map((i) => [i.skill, i]))
  const evidenceSkills = (cov?.items || []).filter((i) => i.status === 'evidence_not_on_resume').map((i) => i.skill)
  const missingSkills = (cov?.items || []).filter((i) => i.status === 'missing').map((i) => i.skill)
  const inProfile = roles?.some((r) => r.toLowerCase() === data?.role?.toLowerCase())

  return (
    <div className="px-10 py-6 space-y-5">
      <div className={`${CARD} flex flex-wrap items-end gap-3`}>
        <label className="block">
          <span className="block text-[11px] uppercase tracking-wide text-text-secondary mb-1">Role</span>
          <select className={INPUT} value={choice} onChange={(e) => setChoice(e.target.value)} disabled={roles === null}>
            {(roles || []).map((r) => <option key={r} value={r}>{r}</option>)}
            <option value={CUSTOM}>Other role…</option>
          </select>
        </label>
        {choice === CUSTOM && (
          <input className={`${INPUT} w-72`} placeholder="Type a job title, e.g. Payroll Specialist" maxLength={120}
            value={custom} onChange={(e) => setCustom(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && analyze()} />
        )}
        <button type="button" className={primaryBtn} onClick={analyze} disabled={!role || loading}>
          {loading ? <Loader2 size={14} className="animate-spin" /> : <Search size={14} />} Analyze
        </button>
        {roles?.length === 0 && (
          <p className="text-xs text-text-secondary basis-full">
            No target roles in your career profile yet. Type one, or <Link to="/settings?tab=preferences" className="text-text-primary underline hover:text-text-secondary">add target roles in Settings</Link>.
          </p>
        )}
      </div>

      {loading && <Skeleton rows={6} label="Reading your scraped jobs…" />}
      {!loading && error && <ErrorState title="Could not load market data" description={error} onRetry={analyze} />}
      {!loading && !error && !data && (
        <EmptyState icon={LineChart} title="Pick a role to see its market"
          description="Demand, requested skills, seniority and salary are computed from jobs you have scraped." />
      )}

      {!loading && !error && data && (
        <>
          <p className="text-xs text-text-secondary">
            Based on <b className="text-text-primary">{data.sample_size}</b> postings for “{data.role}” scraped in the last {data.window_days} days
            ({data.prior_sample_size} in the {data.window_days} days before). Matched by job title.
          </p>

          {data.low_data && (
            <div role="status" className={`${CARD} border-warning/30 flex items-start gap-3`}>
              <AlertTriangle size={18} className="text-warning mt-0.5 shrink-0" />
              <div className="flex-1 text-sm">
                <p className="text-text-primary font-medium">Low data — fewer than {data.low_data_threshold} postings</p>
                <p className="text-text-secondary mt-1">
                  Percentages below are not reliable yet. A fresh scrape of API job boards searches your career profile's target roles
                  {!inProfile && <> — “{data.role}” is not one of them, so <Link to="/settings?tab=preferences" className="text-text-primary underline hover:text-text-secondary">add it in Settings</Link> first</>}.
                </p>
              </div>
              <button type="button" className={secondaryBtn} onClick={freshScrape} disabled={scraping}>
                {scraping ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />} Run fresh scrape
              </button>
            </div>
          )}

          {data.sample_size === 0 ? (
            <EmptyState icon={Search} title={`No scraped postings for “${data.role}” in the last ${data.window_days} days`}
              description="Run a scrape (above) or try a broader title." />
          ) : (
            <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
              <div className={CARD}>
                <p className={H}>Demand</p>
                <p className="text-3xl font-bold font-mono text-text-primary">{data.demand.last_30d}</p>
                <p className="text-xs text-text-secondary mt-1 flex items-center gap-1">
                  {data.demand.change_pct === null ? <Minus size={12} /> : data.demand.change_pct >= 0
                    ? <TrendingUp size={12} className="text-success" /> : <TrendingDown size={12} className="text-danger" />}
                  {data.demand.change_pct === null ? 'No prior-period data' : `${data.demand.change_pct > 0 ? '+' : ''}${data.demand.change_pct}% vs prior ${data.window_days}d (${data.demand.prior_30d})`}
                </p>
                <p className={`${H} mt-5`}>Salary (parsed from posts)</p>
                {data.salary.length === 0 ? <p className="text-xs text-text-tertiary">No salary ranges found in these postings.</p> : (
                  <ul className="space-y-1 text-xs text-text-secondary">
                    {data.salary.map((s) => (
                      <li key={s.currency}>{fmtMoney(s.min, s.currency)} – {fmtMoney(s.max, s.currency)} · median mid {fmtMoney(s.median_mid, s.currency)} <span className="text-text-tertiary">({s.postings} posts)</span></li>
                    ))}
                  </ul>
                )}
              </div>
              <div className={CARD}>
                <p className={H}>Seniority (from titles)</p>
                <DistList items={data.seniority} labelKey="level" />
                <p className={`${H} mt-5`}>Experience asked</p>
                <DistList items={data.experience} labelKey="bucket" />
              </div>
              <div className={CARD}>
                <p className={H}>Rising skills</p>
                {data.rising_skills.length === 0 ? <p className="text-xs text-text-tertiary">Not enough data in both periods to compare.</p> : (
                  <ul className="space-y-1.5 text-xs">
                    {data.rising_skills.map((r) => (
                      <li key={r.skill} className="flex justify-between text-text-secondary">
                        <span>{r.skill}</span><span className="font-mono text-success">+{r.delta_pts} pts ({r.pct_prior}% → {r.pct_now}%)</span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className={`${CARD} xl:col-span-2`}>
                <div className="flex items-center justify-between mb-3">
                  <p className="text-sm font-semibold text-text-primary">Top requested skills & your coverage</p>
                  {cov && <span className="text-xs text-text-secondary">Coverage on resume: <b className="text-text-primary">{cov.coverage_pct}%</b></span>}
                </div>
                {!cov?.has_resume && (
                  <p className="text-xs text-warning mb-3">No readable resume uploaded, so nothing can count as “on resume”. <Link to="/settings" className="text-text-primary underline hover:text-text-secondary">Upload one in Settings</Link>.</p>
                )}
                {data.top_skills.length === 0 ? <p className="text-xs text-text-tertiary">No known skills detected in these postings.</p> : (
                  <ul className="space-y-1.5">
                    {data.top_skills.map((s) => (
                      <li key={s.skill} className="flex items-center gap-3 text-xs text-text-secondary">
                        <span className="w-36 truncate">{s.skill}</span>
                        <Bar pct={s.pct} />
                        <span className="w-12 text-right font-mono text-text-secondary">{s.pct}%</span>
                        {covBy[s.skill] && <Chip status={covBy[s.skill].status} />}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="text-[11px] text-text-tertiary mt-3">Evidence sources: career profile{cov?.has_snapshot ? ', LinkedIn snapshot' : ''}{cov?.has_resume ? ', uploaded resume' : ''}.</p>
              </div>

              <div className={CARD}>
                <p className={H}>Improve your resume</p>
                <p className="text-xs text-text-secondary mb-3">
                  Regenerates your resume (Resume Builder) emphasising {evidenceSkills.length} skill{evidenceSkills.length === 1 ? '' : 's'} you have evidence for but that are not on your resume. Only skills found in your LinkedIn snapshot/profile are used.
                </p>
                <button type="button" className={primaryBtn} onClick={runImprove} disabled={improve.busy || evidenceSkills.length === 0}>
                  {improve.busy ? <><Loader2 size={14} className="animate-spin" /> Writing resume…</> : <><FileCode2 size={14} /> Improve resume</>}
                </button>
                {evidenceSkills.length === 0 && <p className="text-[11px] text-text-tertiary mt-2">Nothing to emphasise — no evidenced skills missing from your resume.</p>}
                {improve.error && (
                  <p role="alert" className="text-xs text-danger mt-2">{improve.error}{/snapshot/i.test(improve.error) && <> — <Link to="/resume-builder" className="text-text-primary underline hover:text-text-secondary">open Resume Builder</Link></>}</p>
                )}
                {improve.result && (
                  <div className="mt-3 space-y-2 text-xs">
                    <p className="text-text-primary">Estimated coverage: <b>{improve.result.coverage_before}%</b> → <b className="text-success">{improve.result.coverage_after}%</b></p>
                    <p className="text-text-tertiary">{improve.result.coverage_basis}</p>
                    {improve.result.focus_dropped?.length > 0 && <p className="text-warning">Not used (no evidence in snapshot/profile): {improve.result.focus_dropped.join(', ')}</p>}
                    <textarea readOnly rows={6} className={`${INPUT} w-full font-mono text-[11px]`} value={improve.result.latex} />
                    <CopyBtn text={improve.result.latex} />
                  </div>
                )}

                <p className={`${H} mt-6`}>Missing skills</p>
                {missingSkills.length === 0 ? <p className="text-xs text-text-tertiary">None among the top skills.</p> : (
                  <>
                    <p className="text-xs text-text-secondary mb-2">{missingSkills.join(', ')} — these are never added to your resume.</p>
                    <button type="button" className={secondaryBtn} onClick={() => runPlan(missingSkills.slice(0, 6))} disabled={plan.busy}>
                      {plan.busy ? <><Loader2 size={14} className="animate-spin" /> Planning…</> : <><GraduationCap size={14} /> Learning plan</>}
                    </button>
                  </>
                )}
                {plan.error && <p role="alert" className="text-xs text-danger mt-2">{plan.error}</p>}
                {plan.result && (
                  <ul className="mt-3 space-y-3 text-xs text-text-secondary">
                    {plan.result.plan.map((p) => (
                      <li key={p.skill}>
                        <p className="text-text-primary font-medium">{p.skill} <span className="text-text-tertiary">~{p.est_hours}h</span></p>
                        <p className="text-text-secondary">{p.why}</p>
                        <ol className="list-decimal ml-4 mt-1">{p.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
                        {p.proof && <p className="mt-1 text-text-secondary">Evidence to build: {p.proof}</p>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          <div className={CARD}>
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm font-semibold text-text-primary flex items-center gap-2"><Globe size={14} /> Live web refresh <span className="text-[10px] px-1.5 py-0.5 rounded bg-info-bg text-info border border-info/30">Web-sourced</span></p>
                <p className="text-xs text-text-secondary mt-1">Reads public web pages via your browser provider (<Link to="/agents?tab=connectors" className="text-text-primary underline hover:text-text-secondary">Agent Hub › Connectors</Link>). Not from your scraped jobs.</p>
              </div>
              <div className="flex gap-2">
                {web.busy && <button type="button" className={secondaryBtn} onClick={() => setWeb({ busy: false, result: null, error: '' })}><X size={14} /> Cancel</button>}
                <button type="button" className={secondaryBtn} onClick={runWeb} disabled={web.busy}>
                  {web.busy ? <><Loader2 size={14} className="animate-spin" /> Searching the web…</> : <><RefreshCw size={14} /> Refresh from web</>}
                </button>
              </div>
            </div>
            {web.error && <p role="alert" className="text-xs text-danger mt-3">{web.error}</p>}
            {web.result && (
              <div className="mt-3 text-xs space-y-2">
                {web.result.trends.length === 0 && <p className="text-text-tertiary">No cited trends could be extracted from the pages read.</p>}
                {web.result.trends.map((t, i) => (
                  <p key={i} className="text-text-secondary"><b className="text-text-primary">{t.name}</b> — {t.summary} <a href={t.url} target="_blank" rel="noreferrer noopener" className="text-info inline-flex items-center gap-0.5 hover:underline">source <ExternalLink size={10} /></a></p>
                ))}
                <p className="text-text-tertiary">Pages read ({web.result.provider}, {web.result.fetched_at} UTC): {web.result.sources.map((s) => s.url).join(' · ')}</p>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export default function MarketIntel() {
  const [tab, setTab] = useTabState('role')
  return (
    <div className="flex flex-col h-full">
      <div className="px-10 pt-8 pb-0">
        <h1 className="text-2xl font-semibold text-fg-primary">Market Intel</h1>
        <p className="text-sm text-fg-muted mt-1">What employers ask for in the roles you target — computed from the jobs you have scraped</p>
        <div className="mt-4"><PageTabs tabs={TABS} activeTab={tab} onTabChange={setTab} /></div>
      </div>
      <div className="flex-1 overflow-y-auto">
        {tab === 'role' && <RoleView />}
        {tab === 'all' && <SkillsIntelligence />}
      </div>
    </div>
  )
}
