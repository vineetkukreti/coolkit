import { useCallback, useEffect, useMemo, useState } from 'react'

/**
 * Tracks a form value against its last-saved baseline.
 * `onDirtyChange` lets the Settings shell warn before leaving a section.
 */
export default function useDirtyForm(initial, onDirtyChange) {
  const [baseline, setBaseline] = useState(initial)
  const [value, setValue] = useState(initial)
  const [savedAt, setSavedAt] = useState(null)

  const dirty = useMemo(() => JSON.stringify(value) !== JSON.stringify(baseline), [value, baseline])

  useEffect(() => { onDirtyChange?.(dirty) }, [dirty, onDirtyChange])

  useEffect(() => {
    if (!dirty) return
    const h = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', h)
    return () => window.removeEventListener('beforeunload', h)
  }, [dirty])

  const reset = useCallback((next) => { setBaseline(next); setValue(next) }, [])
  const discard = useCallback(() => setValue(baseline), [baseline])
  const markSaved = useCallback((next) => { setBaseline(next ?? value); if (next) setValue(next); setSavedAt(Date.now()) }, [value])
  const set = useCallback((key, v) => { setSavedAt(null); setValue((p) => ({ ...p, [key]: v })) }, [])

  return { value, setValue, set, dirty, reset, discard, markSaved, savedAt }
}
