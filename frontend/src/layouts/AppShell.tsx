import {
  Boxes, Clapperboard, ExternalLink, FolderOpen, Home, Image as ImageIcon, ListChecks, LogOut,
  Search, Settings, Sparkles, Zap,
} from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useApp } from '../app/appContext'

const NAV = [
  { group: 'Workspace', items: [
    { to: '/', label: 'Home', icon: Home, end: true },
    { to: '/projects', label: 'My Projects', icon: FolderOpen },
  ] },
  { group: 'Create', items: [
    { to: '/image', label: 'Image Studio', icon: ImageIcon },
    { to: '/video', label: 'Video Studio', icon: Clapperboard },
    { to: '/generate', label: 'AI Generator', icon: Sparkles },
  ] },
  { group: 'Manage', items: [
    { to: '/queue', label: 'Processing Queue', icon: ListChecks },
    { to: '/models', label: 'AI Model Center', icon: Boxes },
    { to: '/settings', label: 'Settings', icon: Settings },
  ] },
]

function Sidebar() {
  const { connected } = useApp()
  return (
    <nav className="sidebar" aria-label="Main navigation">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true"><Zap size={17} /></span>
        <span className="brand-name">AI Kinz Studio</span>
      </div>
      {NAV.map((g) => (
        <div key={g.group}>
          <div className="nav-group">{g.group}</div>
          {g.items.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className="nav-link" title={label}>
              <Icon size={17} /><span className="label">{label}</span>
            </NavLink>
          ))}
        </div>
      ))}
      <div className="sidebar-foot">
        <strong style={{ display: 'flex', gap: 8, alignItems: 'center' }}><Zap size={14} /> Local first</strong>
        <span className="small muted">Your media stays on this computer.</span>
        <span className="small" style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <span className={`dot ${connected ? 'on' : 'off'}`} /> {connected ? 'Live updates connected' : 'Live updates offline'}
        </span>
      </div>
    </nav>
  )
}

function TopBar() {
  const { me, connected } = useApp()
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  useEffect(() => {
    const close = (e: MouseEvent) => { if (!menuRef.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  function submit(e: FormEvent) {
    e.preventDefault()
    navigate(`/projects${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ''}`)
  }

  return (
    <header className="topbar">
      <form className="search" role="search" onSubmit={submit}>
        <Search size={16} />
        <input aria-label="Search projects" placeholder="Search projects…" value={q} onChange={(e) => setQ(e.target.value)} />
      </form>
      <div className="topbar-right">
        <span className="server-pill" title="Connection to the AI Kinz server on this computer">
          <span className={`dot ${connected ? 'on' : 'off'}`} />
          <span className="label">Local server · {connected ? 'running' : 'unreachable'}</span>
        </span>
        <div className="menu" ref={menuRef}>
          <button type="button" className="btn ghost" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            <span className="avatar" aria-hidden="true">{me?.username?.[0]?.toUpperCase() ?? '?'}</span>
            <span className="label">{me?.username ?? ''}</span>
          </button>
          {open && (
            <div className="menu-pop" role="menu">
              <div className="menu-head"><span className="small muted">Signed in as</span> <strong>{me?.username}</strong></div>
              <a role="menuitem" href="/"><ExternalLink size={15} /> Open the original app</a>
              <a role="menuitem" href="/logout"><LogOut size={15} /> Sign out</a>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}

export function AppShell() {
  const { pathname } = useLocation()
  const flush = ['/image', '/video'].some((p) => pathname.startsWith(p))
  return (
    <div className="shell">
      <Sidebar />
      <div className="main">
        <TopBar />
        <main className={`content ${flush ? 'flush' : ''}`} id="main">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
