import { useState } from 'react'

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const run = async (action: () => Promise<void>, message = '') => {
    setBusy(true); setError(''); setSuccess('')
    try { await action(); setSuccess(message) } catch (cause) { setError((cause as Error).message) } finally { setBusy(false) }
  }
  return { busy, error, success, run, reset: () => { setError(''); setSuccess('') } }
}
