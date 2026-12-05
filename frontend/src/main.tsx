import React, { useEffect, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Activity, ArrowRight, BookOpen, Building2, ChevronRight, CircleHelp, ClipboardList, Factory, GitBranch, LayoutDashboard, LogOut, Menu, ReceiptText, Settings2, ShieldCheck, X } from 'lucide-react'
import '@fontsource-variable/dm-sans'
import './style.css'
import { api, send, session } from './api'
import type { User } from './types'
import { buyer, ErrorNotice, Field, initials, Pending, roleLabels } from './ui'
import { Dashboard } from './dashboard'
import { RequestDetail, RequestEditor, Requests } from './requests'
import { Knowledge, Operations, OrderDetail, Orders, OrganizationAdmin, Platform, Suppliers, Workflows } from './workspace'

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
const demoUsers = [
  { label: 'Procurement Manager', email: 'buyer@meridian.example', organization: 'meridian' },
  { label: 'Employee', email: 'employee@meridian.example', organization: 'meridian' },
  { label: 'Approver', email: 'reviewer@meridian.example', organization: 'meridian' },
  { label: 'Organization Admin', email: 'admin@meridian.example', organization: 'meridian' },
  { label: 'Super Admin', email: 'platform@rivet.example', organization: '' },
  { label: 'Keystone Manager', email: 'buyer@keystone.example', organization: 'keystone' },
  { label: 'Larkspur Manager', email: 'buyer@larkspur.example', organization: 'larkspur' },
]

function Brand() {
  return <div className="brand"><div className="brand-symbol" aria-hidden="true"><i /><i /><i /></div><span>rivet<span className="brand-dot">.</span></span></div>
}

function Login({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [email, setEmail] = useState('')
  const [organization, setOrganization] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [showDemo, setShowDemo] = useState(true)
  const navigate = useNavigate()
  const signIn = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const response = await send<{ token: string }>('/auth/login', {
        organization: organization.trim().toLowerCase() || null, email, password,
      })
      session.set(response.token)
      onSignedIn(await api<User>('/me'))
      navigate('/', { replace: true })
    } catch (cause) {
      setError((cause as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return <div className="login-page"><div className="login-art">
    <Brand /><div className="login-decoration" aria-hidden="true"><b /><b /><b /><b /><b /></div>
    <div className="login-copy"><p>PROCUREMENT WORKSPACE</p><h1>Every purchase<br />has a paper trail.</h1>
      <span>Review quotations, check policy, and make purchasing decisions with evidence you can inspect.</span></div>
    <footer><ShieldCheck size={16} /> Tenant-scoped workspace</footer>
  </div><main className="login-main"><div className="login-form">
    <h1>Sign in to Rivet</h1><p>Open your procurement workspace.</p><ErrorNotice message={error} />
    <form className="stack" onSubmit={signIn}>
      <Field label="Organization slug"><input value={organization} onChange={(event) => setOrganization(event.target.value)}
        autoCapitalize="none" maxLength={40} placeholder="Leave blank for platform administration" /></Field>
      <Field label="Email"><input type="email" value={email} onChange={(event) => setEmail(event.target.value)} autoComplete="username" required /></Field>
      <Field label="Password"><input type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required /></Field>
      <button type="submit" className="button primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<ArrowRight size={17} /></button>
    </form>
    <div className="demo-accounts">
      <button className="plain-button" type="button" onClick={() => setShowDemo(!showDemo)} aria-expanded={showDemo}><CircleHelp size={16} /> Synthetic demo accounts <ChevronRight size={15} /></button>
      {showDemo && <><p>Choose an account to fill in the demo credentials.</p><div className="demo-choices">
        {demoUsers.map((demo) => <button key={demo.email} type="button" className={`demo-choice ${demo.email === email ? 'chosen' : ''}`}
          onClick={() => { setEmail(demo.email); setOrganization(demo.organization); setPassword('Rivet-demo-2026!'); setError('') }}>{demo.label}</button>)}
      </div></>}
    </div>
  </div></main></div>
}

function Shell({ user, onSignOut }: { user: User; onSignOut: () => void }) {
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

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(Boolean(session.get()))
  useEffect(() => {
    const signout = () => setUser(null)
    window.addEventListener('rivet:signout', signout)
    if (session.get()) api<User>('/me').then(setUser).catch(() => session.clear()).finally(() => setLoading(false))
    return () => window.removeEventListener('rivet:signout', signout)
  }, [])
  return loading ? <Pending /> : user ? <Shell user={user} onSignOut={() => setUser(null)} /> : <Login onSignedIn={setUser} />
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><BrowserRouter><App /></BrowserRouter></React.StrictMode>)
