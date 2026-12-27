import type { TaskStatus } from '../types/api'

const STATUSES: Record<TaskStatus, { label: string; symbol: string; colour: string }> = {
  QUEUED: { label: 'Queued', symbol: '○', colour: 'border-muted bg-white text-text' },
  RUNNING: { label: 'Running', symbol: '◐', colour: 'border-ink bg-white text-ink' },
  WAITING_APPROVAL: {
    label: 'Waiting for approval',
    symbol: '!',
    colour: 'border-wait bg-wait-soft text-wait',
  },
  CANCEL_REQUESTED: {
    label: 'Cancelling',
    symbol: '◌',
    colour: 'border-wait bg-wait-soft text-wait',
  },
  SUCCEEDED: { label: 'Succeeded', symbol: '✓', colour: 'border-pass bg-stripe text-pass' },
  FAILED: { label: 'Failed', symbol: '✕', colour: 'border-pencil bg-pencil-soft text-pencil' },
  CANCELLED: { label: 'Cancelled', symbol: '–', colour: 'border-muted bg-desk text-muted' },
}

/** Always shows words and a symbol, never colour alone. */
export function StatusBadge({ status }: { status: TaskStatus }) {
  const { label, symbol, colour } = STATUSES[status]
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-sm font-semibold whitespace-nowrap ${colour}`}
    >
      <span aria-hidden="true">{symbol}</span>
      <span>{label}</span>
    </span>
  )
}
