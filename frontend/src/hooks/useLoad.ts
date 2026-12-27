import { useEffect, useState } from 'react'

type LoadState<T> =
  | { status: 'loading' }
  | { status: 'error'; error: Error }
  | { status: 'ready'; data: T }

/**
 * Loads data when a component appears, and gives you `reload`.
 * While reloading, data that is already shown stays on screen and `reloading` is true.
 * `load` must stay the same between renders: use a function defined outside the component, or
 * useCallback.
 */
export function useLoad<T>(load: () => Promise<T>) {
  const [state, setState] = useState<LoadState<T>>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const [reloading, setReloading] = useState(false)

  useEffect(() => {
    let active = true
    function show(next: LoadState<T>) {
      if (!active) return
      setState(next)
      setReloading(false)
    }
    load().then(
      (data) => show({ status: 'ready', data }),
      (error: Error) => show({ status: 'error', error }),
    )
    return () => {
      active = false // ignore an answer that arrives after we left
    }
  }, [load, attempt])

  function reload() {
    setState((shown) => (shown.status === 'ready' ? shown : { status: 'loading' }))
    setReloading(true)
    setAttempt((n) => n + 1)
  }

  return { state, reload, reloading }
}
