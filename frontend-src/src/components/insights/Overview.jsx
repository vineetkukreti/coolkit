import { useEffect, useState } from 'react'
import { Lightbulb, Search } from 'lucide-react'
import { api } from '../../lib/api'
import { Card, Badge, Skeleton, EmptyState, ErrorState } from '../ui'

const pct = (v) => (v == null ? '—' : `${Math.round(v * 100)}%`)
const CHANNEL_LABEL = { email: 'Email', linkedin: 'LinkedIn', referral: 'Referral', portal: 'Job portal' }

function RateTable({ rows, keyName, labelFor, caption }) {
  return (
    <table className="w-full text-[13px]">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr className="bg-surface-2 text-xs font-medium text-text-secondary">
          <th scope="col" className="text-left px-4 h-9">{caption}</th>
          <th scope="col" className="text-right px-4">Contacted</th>
          <th scope="col" className="text-right px-4">Replied</th>
          <th scope="col" className="text-right px-4">Reply rate</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r[keyName]} className="border-b border-border-subtle h-11">
            <th scope="row" className="text-left px-4 font-normal text-text-primary">{labelFor ? labelFor(r[keyName]) : r[keyName]}</th>
            <td className="text-right px-4 tabular-nums">{r.contacted}</td>
            <td className="text-right px-4 tabular-nums">{r.replied}</td>
            <td className="text-right px-4 tabular-nums">{pct(r.rate)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export default function Overview() {
  const [state, setState] = useState({ loading: true, error: null, data: null })
  const [nonce, setNonce] = useState(0)
  useEffect(() => {
    let live = true
    api.getInsightsOverview().then((data) => live && setState({ loading: false, error: null, data }))
      .catch((error) => live && setState({ loading: false, error, data: null }))
    return () => { live = false }
  }, [nonce])
  const load = () => { setState({ loading: true, error: null, data: null }); setNonce((n) => n + 1) }

  const { loading, error, data } = state
  if (loading) return <div className="px-8 py-6"><Skeleton rows={6} height={44} label="Loading overview" /></div>
  if (error) return <ErrorState title="Couldn't load the overview" description={error.message} onRetry={load} />
  if (!data.funnel[0].count) {
    return <EmptyState icon={Search} title="No applications to analyse yet"
      description="Save, apply to or email a few jobs and the funnel appears here."
      action={{ label: 'Find jobs', to: '/find', icon: Search, primary: true }} />
  }
  const top = data.funnel[0].count || 1
  const ttr = data.time_to_response
  const recs = data.recommendations

  return (
    <div className="px-8 py-6 flex flex-col gap-6">
      {data.low_data && (
        <p role="status" className="rounded-md bg-warning-bg text-warning text-sm p-3">
          Only {data.sample_size} contacted so far. Rates below are early signals; they settle after about {data.low_data_threshold}.
        </p>
      )}

      <Card title="Funnel">
        <ol className="flex flex-col gap-3" aria-label="Funnel from saved to offer">
          {data.funnel.map((s, i) => (
            <li key={s.stage} className="grid grid-cols-[90px_1fr_auto] items-center gap-3">
              <span className="text-sm font-medium text-text-primary">{s.stage}</span>
              <span className="h-5 rounded-sm bg-surface-2 overflow-hidden" aria-hidden="true">
                <span className="block h-full rounded-sm" style={{ width: `${(s.count / top) * 100}%`, background: i === data.funnel.length - 1 ? 'var(--chart-1)' : 'var(--chart-2)' }} />
              </span>
              <span className="text-[13px] text-text-secondary tabular-nums text-right min-w-[120px]">
                <span className="text-text-primary font-medium">{s.count}</span>
                {s.conversion != null && <> · {pct(s.conversion)} of previous</>}
              </span>
            </li>
          ))}
        </ol>
        <p className="text-xs text-text-tertiary mt-3">Screen = {data.definitions.Screen} Replied = {data.definitions.Replied}</p>
      </Card>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6 items-start">
        <Card title="Reply rate by channel" padded={false} className="overflow-hidden">
          <RateTable rows={data.by_channel} keyName="channel" labelFor={(k) => CHANNEL_LABEL[k] || k} caption="Channel" />
        </Card>
        <Card title="Reply rate by resume version">
          {data.resume_version_tracked
            ? <div className="-mx-5 -mb-5"><RateTable rows={data.by_resume_version} keyName="resume_version" caption="Resume version" /></div>
            : <p className="text-sm text-text-secondary">Resume versions aren't recorded on applications yet, so this can't be split. It fills in once applications store which resume was sent.</p>}
        </Card>
      </div>

      <Card title="Time to response">
        {ttr.count ? (
          <dl className="grid grid-cols-3 gap-4">
            {[['Median', ttr.median_days], ['Fastest', ttr.fastest_days], ['Slowest', ttr.slowest_days]].map(([l, v]) => (
              <div key={l}><dt className="text-[13px] text-text-secondary">{l}</dt><dd className="text-2xl leading-8 font-semibold tabular-nums">{v} d</dd></div>
            ))}
          </dl>
        ) : <p className="text-sm text-text-secondary">No replies with a detected time yet.</p>}
        <p className="text-xs text-text-tertiary mt-3">Based on {ttr.count} {ttr.scope}.</p>
      </Card>

      <Card title="Recommendations" action={<Badge>n = {recs.sample_size} emails</Badge>}>
        {recs.low_data && <p className="text-sm text-text-secondary mb-3">Not enough sent emails for reliable patterns yet. Treat these as hints.</p>}
        {recs.items.length === 0 ? (
          <EmptyState icon={Lightbulb} title="No recommendations yet" description="They appear once there are enough sends and replies to compare." />
        ) : (
          <ul className="-mx-5 divide-y divide-border-subtle">
            {recs.items.map((r, i) => (
              <li key={i} className="px-5 py-3">
                <p className="text-sm font-medium text-text-primary flex items-center gap-2">
                  {r.action} <Badge tone={r.impact === 'high' ? 'info' : 'neutral'}>{r.impact} impact</Badge>
                </p>
                <p className="text-[13px] text-text-secondary mt-1">{r.reasoning}</p>
              </li>
            ))}
          </ul>
        )}
        <p className="text-xs text-text-tertiary mt-3">Rule-based, from your own outreach history.</p>
      </Card>
    </div>
  )
}
