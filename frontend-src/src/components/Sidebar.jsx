import { NavLink, useNavigate } from 'react-router-dom'
import {
  House, Compass, Kanban, Users, CalendarClock, Send, Zap, Inbox, FileText, Sparkles, BarChart3, Search, LogOut,
} from 'lucide-react'
import { useAuth } from '../lib/auth'

// Target IA (designs/coolkit_screen.pen › Sidebar). /apply, /skills and /logs stay routable but are not in nav.
const NAV_GROUPS = [
  {
    label: 'Work',
    items: [
      { to: '/', icon: House, label: 'Today' },
      { to: '/find', icon: Compass, label: 'Discover' },
      { to: '/pipeline', icon: Kanban, label: 'Pipeline' },
      { icon: Users, label: 'Contacts', soon: true },
      { icon: CalendarClock, label: 'Interviews', soon: true },
    ],
  },
  {
    label: 'Engage',
    items: [
      { to: '/apply', icon: Zap, label: 'Auto-apply' },
      { to: '/outreach', icon: Send, label: 'Outreach' },
      { to: '/inbox', icon: Inbox, label: 'Inbox' },
      { icon: FileText, label: 'Documents', soon: true },
    ],
  },
  {
    label: 'Grow',
    items: [
      { to: '/ai-tools', icon: Sparkles, label: 'Copilot' },
      { to: '/insights', icon: BarChart3, label: 'Insights' },
    ],
  },
]

const ITEM = 'flex items-center gap-2.5 h-9 px-3 rounded-lg text-[13px] transition-colors'
const FOCUS = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#A855F7] focus-visible:outline-offset-1'

function NavItem({ to, icon: Icon, label, soon }) {
  if (soon) {
    return (
      <span aria-disabled="true" className={`${ITEM} text-[#6B6B80] cursor-not-allowed select-none`}>
        <Icon size={18} aria-hidden="true" />
        <span className="flex-1">{label}</span>
        <span className="text-[10px] uppercase tracking-wide px-1.5 py-0.5 rounded bg-[#1C1C27] border border-[#2A2A38] text-[#9A9AB0]">
          Soon
        </span>
      </span>
    )
  }
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        `${ITEM} ${FOCUS} ${
          isActive
            ? 'bg-[#A855F722] text-[#F2F2F7] font-semibold'
            : 'text-[#9A9AB0] hover:text-[#F2F2F7] hover:bg-[#1C1C27]'
        }`
      }
    >
      {({ isActive }) => (
        <>
          <Icon size={18} aria-hidden="true" className={isActive ? 'text-[#A855F7]' : ''} />
          {label}
        </>
      )}
    </NavLink>
  )
}

export default function Sidebar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  const displayName = user?.name || user?.email?.split('@')[0] || 'Account'
  const initial = displayName.charAt(0).toUpperCase()

  return (
    <aside className="w-60 min-h-screen bg-[#14141C] border-r border-[#2A2A38] flex flex-col px-3 py-5 shrink-0">
      <div className="flex items-center gap-2.5 mb-5 px-2">
        <div className="w-7 h-7 bg-[#A855F7] rounded-lg" aria-hidden="true" />
        <span className="text-base font-bold text-[#F2F2F7]">coolkit</span>
      </div>

      {/* Visual only for now — command palette not wired yet */}
      <div
        className="flex items-center gap-2 h-9 px-3 mb-5 rounded-lg bg-[#1C1C27] border border-[#2A2A38] text-[13px] text-[#9A9AB0]"
        aria-hidden="true"
      >
        <Search size={15} />
        <span className="flex-1">Search or capture</span>
        <kbd className="text-[11px] font-sans px-1.5 rounded border border-[#2A2A38] text-[#9A9AB0]">⌘K</kbd>
      </div>

      <nav aria-label="Main" className="flex flex-col gap-4 flex-1">
        {NAV_GROUPS.map(group => (
          <div key={group.label}>
            <p className="px-3 mb-1 text-[11px] font-semibold uppercase tracking-wider text-[#6B6B80]">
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

      {user && (
        <div className="mt-3 flex items-center gap-1 p-1.5 rounded-xl bg-[#1C1C27] border border-[#2A2A38]">
          <NavLink
            to="/settings"
            title={user.email}
            className={`flex items-center gap-2.5 flex-1 min-w-0 p-1 rounded-lg hover:bg-[#2A2A38] ${FOCUS}`}
          >
            <span className="w-8 h-8 shrink-0 rounded-full bg-[#A855F722] text-[#A855F7] text-sm font-semibold flex items-center justify-center" aria-hidden="true">
              {initial}
            </span>
            <span className="min-w-0">
              <span className="block text-[13px] font-medium text-[#F2F2F7] truncate">{displayName}</span>
              <span className="block text-xs text-[#9A9AB0]">Settings</span>
            </span>
          </NavLink>
          <button
            type="button"
            onClick={handleLogout}
            aria-label="Log out"
            title="Log out"
            className={`p-2 rounded-lg text-[#9A9AB0] hover:text-[#EF4444] hover:bg-[#2A2A38] ${FOCUS}`}
          >
            <LogOut size={16} aria-hidden="true" />
          </button>
        </div>
      )}
    </aside>
  )
}
