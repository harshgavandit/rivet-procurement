import { useCallback, useEffect, useState } from 'react'

const TOKEN = 'rivet.local.session'
export const session = {
  get: () => sessionStorage.getItem(TOKEN),
  set: (value: string) => sessionStorage.setItem(TOKEN, value),
  clear: () => sessionStorage.removeItem(TOKEN),
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  const token = session.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const response = await fetch(`/api${path}`, { ...options, headers })
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/login') {
      session.clear()
      window.dispatchEvent(new Event('rivet:signout'))
    }
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map((item) => `${item.loc?.slice(1).join(' / ') || 'Input'} · ${item.msg}`).join('. ')
      : 'The server is unavailable. Please try again.')
  }
  return body as T
}
export const send = <T,>(path: string, body?: unknown, method = 'POST') =>
  api<T>(path, { method, body: body instanceof FormData ? body : body === undefined ? undefined : JSON.stringify(body) })

export function useResource<T>(path: string | null, refreshMs = 0) {
  const [state, setState] = useState<{ path: string | null; data?: T; error?: string }>({ path: null })
  const [version, setVersion] = useState(0)
  const reload = useCallback(() => setVersion((current) => current + 1), [])
  useEffect(() => {
    if (!path) return
    const abort = new AbortController()
    const get = async () => {
      try {
        const result = await api<T>(path, { signal: abort.signal })
        if (!abort.signal.aborted) setState({ path, data: result })
      } catch (error) {
        if (!abort.signal.aborted) setState((current) => ({
          path, data: current.path === path ? current.data : undefined,
          error: error instanceof Error ? error.message : 'Unable to load this page',
        }))
      }
    }
    void get()
    const timer = refreshMs ? window.setInterval(() => void get(), refreshMs) : undefined
    return () => { abort.abort(); window.clearInterval(timer) }
  }, [path, refreshMs, version])
  return { data: state.path === path ? state.data : undefined, error: state.path === path ? state.error : undefined, reload }
}
