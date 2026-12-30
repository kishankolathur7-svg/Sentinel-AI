import { useEffect, useState } from 'react'
import { api, changes } from '../services/api'
import type { MyCounts } from '../types/api'

const NEXT_LOOK = 5_000

/**
 * Counts of the person's own tasks and files. Looks again on every new page, after every change,
 * and every few seconds while the AI is busy. If the server does not answer, the last counts stay.
 */
export function useMyCounts(userToken: string | undefined, path: string) {
  const [counts, setCounts] = useState<MyCounts | null>(null)

  useEffect(() => {
    if (!userToken) return
    let active = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let newest = 0

    async function look() {
      clearTimeout(timer)
      const mine = ++newest
      const found = await api.getMyCounts().catch(() => null)
      if (!active || mine !== newest || !found) return
      setCounts(found)
      if (countBusy(found) + (found.documents.UNREAD ?? 0) > 0) timer = setTimeout(look, NEXT_LOOK)
    }

    void look()
    changes.addEventListener('change', look)
    return () => {
      active = false
      clearTimeout(timer)
      changes.removeEventListener('change', look)
    }
  }, [userToken, path])

  return counts
}

export const countBusy = ({ tasks }: MyCounts) => (tasks.QUEUED ?? 0) + (tasks.RUNNING ?? 0)
