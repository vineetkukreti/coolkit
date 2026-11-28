import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate } from 'react-router-dom'
import {
  House, Compass, Kanban, Users, CalendarClock, Send, Zap, Inbox, FileText, Sparkles, BarChart3, Search,
  LogOut, Settings as SettingsIcon, Bot, Sun, Moon, Monitor, ChevronsUpDown, Check,
} from 'lucide-react'
import { useAuth } from '../lib/auth'
import { useTheme } from '../lib/theme'
import { FOCUS_RING } from './ui/Button'
import Badge from './ui/Badge'

// Ledger IA (DESIGN_SYSTEM.md §5, §6.8): ≤10 items, Settings lives in the user menu.
// Routes without a nav item stay reachable: /resume-builder (from Documents), /market (Insights tab),
// /agents (user menu), /skills, /logs.
const NAV_GROUPS = [
  {
    label: 'Work',
    items: [
      { to: '/', icon: House, label: 'Today' },
      { to: '/find', icon: Compass, label: 'Discover' },
      { to: '/pipeline', icon: Kanban, label: 'Pipeline' },
      { to: '/contacts', icon: Users, label: 'Contacts' },
      { to: '/interviews', icon: CalendarClock, label: 'Interviews' },
    ],
  },
  {
    label: 'Engage',
    items: [
      { to: '/apply', icon: Zap, label: 'Apply' },
      { to: '/outreach', icon: Send, label: 'Outreach' },
      { to: '/inbox', icon: Inbox, label: 'Inbox' },
      { to: '/documents', icon: FileText, label: 'Documents', also: ['/resume-builder'] },
    ],
  },
  {
    label: 'Grow',
    items: [
      { to: '/ai-tools', icon: Sparkles, label: 'Copilot' },
      { to: '/insights', icon: BarChart3, label: 'Insights', also: ['/market', '/skills'] },
    ],
  },
]

const ITEM = `flex items-center gap-2.5 h-8 px-2.5 rounded-md text-sm font-medium transition-colors duration-[var(--motion-fast)] ${FOCUS_RING}`

function isActivePath(pathname, to, also = []) {
  const match = (p) => (p === '/' ? pathname === '/' : pathname === p || pathname.startsWith(`${p}/`))
  return match(to) || also.some(match)
}

function NavItem({ to, icon: Icon, label, soon, also }) {
  const { pathname } = useLocation()
  if (soon) {
    return (
      <span aria-disabled="true" className={`${ITEM} text-text-tertiary cursor-not-allowed select-none`}>
        <Icon size={16} aria-hidden="true" />
        <span className="flex-1">{label}</span>
        <Badge>Soon</Badge>
      </span>
    )
  }
  const active = isActivePath(pathname, to, also)
  return (
    <Link
      to={to}
      aria-current={active ? 'page' : undefined}
      className={`${ITEM} ${active
        ? 'bg-surface-2 text-text-primary'
        : 'text-text-secondary hover:bg-surface-2 hover:text-text-primary'}`}
    >
      <Icon size={16} aria-hidden="true" className={active ? 'text-accent' : ''} />
      {label}
    </Link>
  )
}

const THEMES = [
  { key: 'light', label: 'Light', icon: Sun },
  { key: 'dark', label: 'Dark', icon: Moon },
  { key: 'system', label: 'System', icon: Monitor },
]

const MENU_ITEM = `w-full flex items-center gap-2.5 h-8 px-2.5 rounded-md text-sm text-text-secondary hover:bg-surface-2 hover:text-text-primary ${FOCUS_RING}`

function UserMenu({ user, onLogout }) {
  const [open, setOpen] = useState(false)
  const [theme, setTheme] = useTheme()
  const rootRef = useRef(null)
  const triggerRef = useRef(null)
  const { pathname } = useLocation()

  useEffect(() => {
    if (!open) return
    const onDown = (e) => { if (!rootRef.current?.contains(e.target)) setOpen(false) }
    const onKey = (e) => { if (e.key === 'Escape') { setOpen(false); triggerRef.current?.focus() } }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open])

  const displayName = user?.name || user?.email?.split('@')[0] || 'Account'
  const initial = displayName.charAt(0).toUpperCase()
  const settingsActive = isActivePath(pathname, '/settings', ['/agents'])

  return (
    <div ref={rootRef} className="relative mt-3">
      {open && (
        <div
          id="user-menu"
          className="absolute bottom-full left-0 right-0 mb-2 p-1.5 bg-surface border border-border rounded-lg shadow-md z-20"
        >
          <NavLink to="/settings" onClick={() => setOpen(false)} className={MENU_ITEM}>
            <SettingsIcon size={16} aria-hidden="true" /> Settings
          </NavLink>
          <NavLink to="/agents" onClick={() => setOpen(false)} className={MENU_ITEM}>
            <Bot size={16} aria-hidden="true" /> Agent hub
          </NavLink>

          <div className="my-1.5 border-t border-border-subtle" />
          <p id="theme-label" className="px-2.5 pt-1 pb-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-text-tertiary">
            Theme
          </p>
          <div role="radiogroup" aria-labelledby="theme-label" className="flex flex-col">
            {THEMES.map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={theme === key}
                onClick={() => setTheme(key)}
                className={MENU_ITEM}
              >
                <Icon size={16} aria-hidden="true" />
                <span className="flex-1 text-left">{label}</span>
                {theme === key && <Check size={14} aria-hidden="true" className="text-text-primary" />}
              </button>
            ))}
          </div>

          <div className="my-1.5 border-t border-border-subtle" />
          <button type="button" onClick={onLogout} className={`${MENU_ITEM} hover:text-danger`}>
            <LogOut size={16} aria-hidden="true" /> Log out
          </button>
        </div>
      )}

      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={open ? 'user-menu' : undefined}
        onClick={() => setOpen((o) => !o)}
        title={user?.email}
        className={`w-full flex items-center gap-2.5 p-1.5 rounded-md text-left hover:bg-surface-2 ${settingsActive ? 'bg-surface-2' : ''} ${FOCUS_RING}`}
      >
        <span className="w-8 h-8 shrink-0 rounded-full bg-surface-2 border border-border text-text-primary text-sm font-semibold flex items-center justify-center" aria-hidden="true">
          {initial}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-medium text-text-primary truncate">{displayName}</span>
          <span className="block text-xs text-text-secondary">Settings & theme</span>
        </span>
        <ChevronsUpDown size={14} aria-hidden="true" className={settingsActive ? 'text-accent' : 'text-text-secondary'} />
      </button>
    </div>
  )
}

export default function Sidebar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <aside className="w-60 min-h-screen bg-surface border-r border-border flex flex-col px-3 py-5 shrink-0">
      <div className="flex items-center gap-2.5 mb-5 px-2.5">
        {/* Brand mark: neutral tile with a "c" + check glyph cut in the surface colour (was a blank tile). */}
        <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true" className="shrink-0 text-text-primary">
          <rect width="24" height="24" rx="6" fill="currentColor" />
          <path d="M14.5 8.2A5 5 0 1 0 14.5 15.8" fill="none" stroke="var(--surface)" strokeWidth="2.2" strokeLinecap="round" />
          <path d="M12.8 12.2l1.7 1.7 3.3-3.6" fill="none" stroke="var(--surface)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="text-[15px] font-semibold text-text-primary">coolkit</span>
      </div>

      {/* Visual only for now: command palette not wired yet */}
      <div
        className="flex items-center gap-2 h-8 px-2.5 mb-1 rounded-md bg-bg border border-border text-sm text-text-tertiary"
        aria-hidden="true"
      >
        <Search size={14} />
        <span className="flex-1">Search or capture</span>
        <kbd className="text-[11px] font-sans px-1.5 rounded-sm border border-border text-text-tertiary">⌘K</kbd>
      </div>

      <nav aria-label="Main" className="flex flex-col flex-1">
        {NAV_GROUPS.map(group => (
          <div key={group.label} className="mt-5">
            <p className="px-2.5 mb-1 text-[11px] leading-4 font-semibold uppercase tracking-[0.06em] text-text-tertiary">
              {group.label}
            </p>
            <ul className="flex flex-col gap-0.5">
              {group.items.map(item => (
                <li key={item.label}><NavItem {...item} /></li>
              ))}
            </ul>
          </div>
        ))}
      </nav>

      {user && <UserMenu user={user} onLogout={handleLogout} />}
    </aside>
  )
}
