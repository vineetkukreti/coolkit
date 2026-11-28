import { useCallback, useEffect, useState } from 'react'

// Theme preference: 'light' | 'dark' | 'system'. Mirrors the pre-mount script in index.html.
export const THEME_KEY = 'coolkit-theme'

export function readTheme() {
  try {
    const t = localStorage.getItem(THEME_KEY)
    return t === 'light' || t === 'dark' ? t : 'system'
  } catch {
    return 'system'
  }
}

export function applyTheme(theme) {
  const root = document.documentElement
  if (theme === 'light' || theme === 'dark') root.dataset.theme = theme
  else delete root.dataset.theme // follow prefers-color-scheme
}

export function useTheme() {
  const [theme, setThemeState] = useState(readTheme)
  useEffect(() => { applyTheme(theme) }, [theme])
  const setTheme = useCallback((t) => {
    try {
      if (t === 'system') localStorage.removeItem(THEME_KEY)
      else localStorage.setItem(THEME_KEY, t)
    } catch { /* storage unavailable: still apply for this session */ }
    setThemeState(t)
  }, [])
  return [theme, setTheme]
}
