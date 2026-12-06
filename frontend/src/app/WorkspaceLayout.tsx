import { useState } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import {
  Activity, BookOpen, Building2, ChevronRight, ClipboardList, Factory, GitBranch, LayoutDashboard, LogOut, Menu, ReceiptText, Settings2, ShieldCheck, X,
} from 'lucide-react'
import { send, session } from '../shared/api'
import type { User } from '../shared/types'
import { buyer, roleLabels } from '../features/auth/access'
import { initials } from '../shared/format'
import { Dashboard } from '../features/dashboard/Dashboard'
import { RequestDetail } from '../features/requests/RequestDetail'
import { RequestEditor } from '../features/requests/RequestEditor'
import { Requests } from '../features/requests/Requests'
import { Knowledge } from '../features/knowledge/Knowledge'
import { Operations } from '../features/operations/Operations'
import { OrderDetail, Orders } from '../features/orders/Orders'
import { OrganizationAdmin, Platform } from '../features/administration/Administration'
import { Suppliers } from '../features/suppliers/Suppliers'
import { Workflows } from '../features/workflows/Workflows'
import { Brand } from './Brand'

const links = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/requests', label: 'Purchase requests', icon: ClipboardList },
  { to: '/suppliers', label: 'Suppliers', icon: Building2 },
  { to: '/orders', label: 'Purchase orders', icon: ReceiptText },
  { to: '/knowledge', label: 'Knowledge base', icon: BookOpen },
  { to: '/workflows', label: 'Workflows', icon: GitBranch },
  { to: '/operations', label: 'AI operations', icon: Activity },
  { to: '/settings', label: 'Organization settings', icon: Settings2 },
]

export function WorkspaceLayout({ user, onSignOut }: { user: User; onSignOut: () => void }) {
  const [mobile, setMobile] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const platform = user.role === 'super_admin'
  const navigation = platform ? [{ to: '/', label: 'Organizations', icon: Building2 }] : links.filter((item) =>
    (item.to !== '/suppliers' || user.role !== 'employee') &&
    (item.to !== '/operations' || buyer(user.role)) && (item.to !== '/settings' || user.role === 'org_admin'))
  const current = navigation.find((item) => item.to !== '/' && location.pathname.startsWith(item.to))?.label ?? navigation[0].label
  const signOut = async () => {
    try { await send('/auth/logout') } finally { session.clear(); onSignOut(); navigate('/', { replace: true }) }
  }
  return <div className="app-shell">
    <a href="#workspace-content" className="skip-link">Skip to content</a>
    {mobile && <button className="mobile-overlay" aria-label="Close menu" onClick={() => setMobile(false)} />}
    <aside className={`sidebar ${mobile ? 'is-open' : ''}`}>
      <div className="sidebar-brand"><Link to="/" onClick={() => setMobile(false)} aria-label="Rivet home"><Brand /></Link>
        <button className="icon-button close-mobile" aria-label="Close navigation" onClick={() => setMobile(false)}><X size={19} /></button></div>
      <div className="tenant-card"><span className="tenant-icon"><Factory size={19} /></span><div>
        <strong>{user.organization || 'Rivet platform'}</strong><small>{platform ? 'Platform administration' : 'Organization workspace'}</small>
      </div></div>
      <p className="nav-label">{platform ? 'PLATFORM' : 'WORKSPACE'}</p>
      <nav aria-label="Workspace navigation">
        {navigation.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={() => setMobile(false)}>
          <Icon size={19} strokeWidth={1.8} /><span>{label}</span>
        </NavLink>)}
      </nav>
      <div className="sidebar-bottom"><div className="demo-indicator"><i /> Synthetic workspace</div>
        <div className="profile"><span className="avatar">{initials(user.name)}</span><div><strong>{user.name}</strong><small>{roleLabels[user.role]}</small></div>
          <button className="icon-button" onClick={() => void signOut()} aria-label="Sign out" title="Sign out"><LogOut size={18} /></button></div>
      </div>
    </aside>
    <div className="shell-body">
      <header className="topbar">
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMobile(true)}><Menu size={22} /></button>
        <div className="breadcrumbs"><span>{platform ? 'Platform' : 'Workspace'}</span><ChevronRight size={14} /><strong>{current}</strong></div>
        <div className="topbar-right"><span className="secure-tag"><ShieldCheck size={15} />{platform ? 'Platform access' : 'Tenant isolated'}</span><div className="top-avatar" title={user.name}>{initials(user.name)}</div></div>
      </header>
      <main id="workspace-content" className="workspace">
        {platform ? <Routes><Route path="/" element={<Platform />} /><Route path="*" element={<Navigate to="/" replace />} /></Routes> :
          <Routes>
            <Route path="/" element={<Dashboard user={user} />} />
            <Route path="/requests" element={<Requests user={user} />} />
            <Route path="/requests/new" element={user.role === 'approver' ? <Navigate to="/requests" replace /> : <RequestEditor />} />
            <Route path="/requests/:id" element={<RequestDetail user={user} />} />
            <Route path="/requests/:id/edit" element={<RequestEditor />} />
            <Route path="/suppliers" element={user.role === 'employee' ? <Navigate to="/" replace /> : <Suppliers user={user} />} />
            <Route path="/orders" element={<Orders />} />
            <Route path="/orders/:id" element={<OrderDetail user={user} />} />
            <Route path="/knowledge" element={<Knowledge user={user} />} />
            <Route path="/workflows" element={<Workflows />} />
            <Route path="/workflows/:id" element={<Workflows />} />
            <Route path="/operations" element={buyer(user.role) ? <Operations /> : <Navigate to="/" replace />} />
            <Route path="/settings" element={user.role === 'org_admin' ? <OrganizationAdmin user={user} /> : <Navigate to="/" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>}
      </main>
    </div>
  </div>
}
