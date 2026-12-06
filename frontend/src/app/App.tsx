import { useEffect, useState } from 'react'
import { api, session } from '../shared/api'
import type { User } from '../shared/types'
import { Pending } from '../shared/components/ui'
import { Login } from '../features/auth/Login'
import { WorkspaceLayout } from './WorkspaceLayout'

export function App() {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(Boolean(session.get()))
  useEffect(() => {
    const signout = () => setUser(null)
    window.addEventListener('rivet:signout', signout)
    if (session.get()) api<User>('/me').then(setUser).catch(() => session.clear()).finally(() => setLoading(false))
    return () => window.removeEventListener('rivet:signout', signout)
  }, [])
  return loading ? <Pending /> : user ? <WorkspaceLayout user={user} onSignOut={() => setUser(null)} /> : <Login onSignedIn={setUser} />
}
