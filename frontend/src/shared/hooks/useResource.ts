import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'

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
