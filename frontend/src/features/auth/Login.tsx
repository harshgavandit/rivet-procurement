import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, ChevronRight, CircleHelp, ShieldCheck } from 'lucide-react'
import { api, send, session } from '../../shared/api'
import type { User } from '../../shared/types'
import { ErrorNotice, Field } from '../../shared/components/ui'
import { Brand } from '../../app/Brand'

const demoUsers = [
  { label: 'Procurement Manager', email: 'buyer@meridian.example', organization: 'meridian' },
  { label: 'Employee', email: 'employee@meridian.example', organization: 'meridian' },
  { label: 'Approver', email: 'reviewer@meridian.example', organization: 'meridian' },
  { label: 'Organization Admin', email: 'admin@meridian.example', organization: 'meridian' },
  { label: 'Super Admin', email: 'platform@rivet.example', organization: '' },
  { label: 'Keystone Manager', email: 'buyer@keystone.example', organization: 'keystone' },
  { label: 'Larkspur Manager', email: 'buyer@larkspur.example', organization: 'larkspur' },
]

export function Login({ onSignedIn }: { onSignedIn: (user: User) => void }) {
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
