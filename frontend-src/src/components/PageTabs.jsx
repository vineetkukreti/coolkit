import { useRef } from 'react'
import { useSearchParams } from 'react-router-dom'

export function useTabState(defaultTab) {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || defaultTab
  const setTab = (key) => setParams({ tab: key }, { replace: true })
  return [tab, setTab]
}

// Ledger tabs (DESIGN_SYSTEM.md §6.9): role=tablist, arrow-key navigation.
export default function PageTabs({ tabs, activeTab, onTabChange }) {
  const refs = useRef([])
  const onKeyDown = (e, i) => {
    const dir = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (!dir) return
    e.preventDefault()
    const next = (i + dir + tabs.length) % tabs.length
    refs.current[next]?.focus()
    onTabChange(tabs[next].key)
  }
  return (
    <div role="tablist" className="flex items-center gap-1 h-9 border-b border-border-subtle">
      {tabs.map((tab, i) => {
        const selected = activeTab === tab.key
        return (
          <button
            key={tab.key}
            ref={(el) => { refs.current[i] = el }}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onTabChange(tab.key)}
            onKeyDown={(e) => onKeyDown(e, i)}
            className={`inline-flex items-center gap-1.5 h-9 px-3 text-sm font-medium border-b-2 -mb-px transition-colors
              focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-[var(--focus-outline)] focus-visible:outline-offset-2 ${
              selected ? 'border-accent text-text-primary' : 'border-transparent text-text-secondary hover:text-text-primary'
            }`}
          >
            {tab.icon && <tab.icon size={14} aria-hidden="true" />}
            {tab.label}
          </button>
        )
      })}
    </div>
  )
}
