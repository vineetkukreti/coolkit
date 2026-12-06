import { useEffect, useState } from 'react'
import { Terminal } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, StatusPill } from './ui'

// Who writes AI text (cold emails, evaluations, extraction, interview prep).
// A coding-agent CLI runs on this machine with its own login — no AI API is called.
const ENGINES = [
  { id: 'claude', label: 'Claude Code', cli: 'claude', hint: 'Runs `claude -p`. Fastest of the three.' },
  { id: 'codex', label: 'Codex CLI', cli: 'codex', hint: 'Runs `codex exec`.' },
  { id: 'agy', label: 'Antigravity (agy)', cli: 'agy', hint: 'Runs `agy -p`.' },
  { id: 'api', label: 'AI APIs', cli: null, hint: 'Local Ollama, then NVIDIA / Gemini keys below.' },
]

export default function AIEngineCard() {
  const { toast } = useToast()
  const [engine, setEngine] = useState(null)
  const [clis, setClis] = useState([])
  const [allowed, setAllowed] = useState(true)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    api.getAgentConnectors()
      .then((r) => {
        setEngine(r.connectors?.ai_engine || 'api')
        setAllowed(r.connectors?.cli_runners_allowed !== false)
        setClis(r.clis || [])
      })
      .catch(() => setEngine('api'))
  }, [])

  async function choose(id) {
    if (id === engine || saving) return
    setSaving(true)
    try {
      await api.saveAgentConnectors({ ai_engine: id })
      setEngine(id)
      const e = ENGINES.find((x) => x.id === id)
      toast({ title: `AI engine: ${e.label}`, type: 'success' })
    } catch (err) {
      toast({ title: 'Could not change AI engine', description: err.message, type: 'error' })
    } finally {
      setSaving(false)
    }
  }

  const installed = (cli) => clis.find((c) => c.name === cli)?.installed

  return (
    <Card title="AI engine" icon={Terminal} badge={engine && <StatusPill ok okText={ENGINES.find((e) => e.id === engine)?.label} />}>
      <p className="text-sm text-text-secondary mb-4">
        Choose who writes your cold emails and does the other AI work. With a coding agent, the app hands it all the
        gathered information (job post, company, your profile) and the agent writes the result — no AI API keys are used.
      </p>
      {!allowed && (
        <p role="status" className="text-xs text-warning mb-3">Coding-agent terminals are only available to the server owner.</p>
      )}
      <div role="radiogroup" aria-label="AI engine" className="grid gap-2 sm:grid-cols-2">
        {ENGINES.map((e) => {
          const isCli = !!e.cli
          const ok = !isCli || installed(e.cli)
          const disabled = saving || (isCli && (!ok || !allowed))
          const active = engine === e.id
          return (
            <button
              key={e.id}
              type="button"
              role="radio"
              aria-checked={active}
              disabled={disabled}
              onClick={() => choose(e.id)}
              className={`text-left rounded-lg border px-3 py-2.5 transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${active ? 'border-accent bg-accent/10' : 'border-border hover:border-border-strong'}`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium text-text-primary">{e.label}</span>
                {isCli && <span className={`text-[11px] ${ok ? 'text-success' : 'text-text-tertiary'}`}>{ok ? 'Installed' : 'Not found'}</span>}
              </div>
              <p className="text-xs text-text-tertiary mt-0.5">{e.hint}</p>
            </button>
          )
        })}
      </div>
      {engine && engine !== 'api' && (
        <p className="text-xs text-text-tertiary mt-3">
          Each request takes about 5–25 seconds and uses your {ENGINES.find((e) => e.id === engine)?.label} plan. At most two run at once.
        </p>
      )}
    </Card>
  )
}
