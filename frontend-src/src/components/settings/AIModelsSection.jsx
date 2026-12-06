import { useEffect, useState } from 'react'
import { Cpu, Sparkles } from 'lucide-react'
import { api } from '../../lib/api'
import { useToast } from '../Toast'
import { Card, SectionHeader, SecretField, StatusPill, TextField } from './ui'
import AIEngineCard from './AIEngineCard'

const DEFAULT_NVIDIA_MODEL = 'minimaxai/minimax-m3.1-flash'

async function testProvider(provider) {
  try {
    const r = await api.testAiProvider(provider)
    return { ok: r.status !== 'error', message: r.message || 'Provider responded.' }
  } catch (e) {
    if (e.status === 404 || e.status === 405) return { ok: false, unavailable: true, message: 'Connection test is not available on this server yet.' }
    return { ok: false, message: e.message || 'Provider did not respond.' }
  }
}

export default function AIModelsSection({ nvidia, gemini, onSecretChanged }) {
  const { toast } = useToast()
  const [nv, setNv] = useState({ set: !!nvidia?.api_key_set, preview: nvidia?.api_key_preview || '' })
  const [gm, setGm] = useState({ set: !!gemini?.api_key_set, preview: gemini?.api_key_preview || '' })
  const [model, setModel] = useState(nvidia?.model || DEFAULT_NVIDIA_MODEL)

  useEffect(() => {
    setNv({ set: !!nvidia?.api_key_set, preview: nvidia?.api_key_preview || '' })
    setModel(nvidia?.model || DEFAULT_NVIDIA_MODEL)
  }, [nvidia])
  useEffect(() => { setGm({ set: !!gemini?.api_key_set, preview: gemini?.api_key_preview || '' }) }, [gemini])

  const masked = (k) => (k.length > 8 ? `••••${k.slice(-4)}` : '••••')

  async function saveKey(provider, key) {
    try {
      if (provider === 'nvidia') { await api.saveNvidia({ api_key: key, model: model.trim() || DEFAULT_NVIDIA_MODEL }); setNv({ set: true, preview: masked(key) }) }
      else { await api.saveGemini({ api_key: key }); setGm({ set: true, preview: masked(key) }) }
      onSecretChanged?.()
      toast({ title: 'API key saved', type: 'success' })
    } catch (e) {
      toast({ title: 'Could not save API key', description: e.message, type: 'error' })
      throw e
    }
  }

  async function removeKey(provider) {
    try {
      await api.removeAiKey(provider)
      if (provider === 'nvidia') setNv({ set: false, preview: '' })
      else setGm({ set: false, preview: '' })
      onSecretChanged?.()
      toast({ title: 'API key removed', type: 'success' })
    } catch (e) {
      toast({ title: 'Could not remove API key', description: e.message, type: 'error' })
    }
  }

  return (
    <>
      <SectionHeader title="AI models" description="Pick who does the AI work. API keys below are only used when the engine is set to AI APIs." />
      <div className="space-y-6">
        <AIEngineCard />
        <Card title="NVIDIA NIM" icon={Cpu} badge={<StatusPill ok={nv.set} />}>
          <div className="space-y-5">
            <SecretField
              label="API key"
              configured={nv.set}
              preview={nv.preview}
              placeholder="nvapi-…"
              onSave={(k) => saveKey('nvidia', k)}
              onRemove={() => removeKey('nvidia')}
              onTest={() => testProvider('nvidia')}
              help="Primary cloud model for evaluations, outreach drafts and interview prep."
            />
            <TextField label="Model" mono value={model} onChange={setModel} help={nv.set ? 'To change the model, click Replace and re-enter your key; the model is saved with it.' : 'Saved together with the API key.'} />
          </div>
        </Card>

        <Card title="Google Gemini" icon={Sparkles} badge={<StatusPill ok={gm.set} />}>
          <SecretField
            label="API key"
            configured={gm.set}
            preview={gm.preview}
            placeholder="AIza…"
            onSave={(k) => saveKey('gemini', k)}
            onRemove={() => removeKey('gemini')}
            onTest={() => testProvider('gemini')}
            help="Fallback model. Get a key at aistudio.google.com."
          />
        </Card>

        {!nv.set && !gm.set && (
          <p role="status" className="text-xs text-warning">No cloud AI key configured. AI features use the local model if it's running, otherwise fall back to simple rules.</p>
        )}
      </div>
    </>
  )
}
