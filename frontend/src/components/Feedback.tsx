import type { ReactNode } from 'react'
import { ApiError } from '../services/api'

export function Loading({ what }: { what: string }) {
  return (
    <p role="status" className="py-8 text-muted">
      Loading {what}…
    </p>
  )
}

export function ErrorMessage({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const traceId = error instanceof ApiError ? error.traceId : null
  return (
    <div role="alert" className="border-2 border-error bg-white p-4 text-ink">
      <p className="font-bold text-error">{error.message}</p>
      {traceId && <p className="mt-1 text-base break-all">Trace id: {traceId}</p>}
      {onRetry && (
        <button type="button" className="button-quiet mt-3" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="bg-white px-6 py-10">
      <h2>{title}</h2>
      <div className="mt-2 max-w-prose">{children}</div>
    </div>
  )
}
