import { useState } from 'react'

interface PageOf<T> {
  items: T[]
  next_cursor: string | null
}

/** Starts with a page that is already loaded, and adds the next one each time you call `loadMore`. */
export function usePages<T>(firstPage: PageOf<T>, loadPage: (cursor: string) => Promise<PageOf<T>>) {
  const [items, setItems] = useState(firstPage.items)
  const [cursor, setCursor] = useState(firstPage.next_cursor)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState<Error | null>(null)

  async function loadMore() {
    if (!cursor || loadingMore) return
    setLoadingMore(true)
    setError(null)
    try {
      const page = await loadPage(cursor)
      setItems((shown) => [...shown, ...page.items])
      setCursor(page.next_cursor)
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setLoadingMore(false)
    }
  }

  return { items, hasMore: cursor !== null, loadMore, loadingMore, error }
}
