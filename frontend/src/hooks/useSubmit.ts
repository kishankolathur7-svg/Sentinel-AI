import { useState, type FormEvent } from 'react'

/** Sends a form once at a time, and keeps the error if it fails. */
export function useSubmit(send: () => Promise<void>) {
  const [error, setError] = useState<Error | null>(null)
  const [sending, setSending] = useState(false)

  async function submit(event?: FormEvent) {
    event?.preventDefault()
    if (sending) return
    setSending(true)
    setError(null)
    try {
      await send()
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setSending(false)
    }
  }

  return { submit, sending, error }
}
