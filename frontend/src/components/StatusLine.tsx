import type { TaskStatus } from '../types/api'

/** The words for each status. Used everywhere, so a status has one name in the whole website. */
export const STATUS_LABELS: Record<TaskStatus, string> = {
  QUEUED: 'Queued',
  RUNNING: 'Running',
  WAITING_APPROVAL: 'Waiting for you',
  CANCEL_REQUESTED: 'Cancelling',
  SUCCEEDED: 'Finished',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
}

const OPEN = 'size-6.5 rounded-full border-6 bg-white'
const BLOCKED = 'h-8.5 w-2 bg-ink'

/** Where the circle sits on the line. It shows the kind of status, not a measured percentage. */
const DRAWINGS: Record<TaskStatus, { at: string; circle: string }> = {
  QUEUED: { at: '0%', circle: `${OPEN} border-off` },
  RUNNING: { at: '45%', circle: `${OPEN} border-ink` },
  WAITING_APPROVAL: { at: '70%', circle: 'size-8.5 rounded-full bg-signal' },
  CANCEL_REQUESTED: { at: '45%', circle: `${OPEN} border-off` },
  SUCCEEDED: { at: '100%', circle: 'size-6.5 rounded-full bg-ink' },
  FAILED: { at: '45%', circle: BLOCKED },
  CANCELLED: { at: '45%', circle: BLOCKED },
}

/** A status in words, next to a small drawing of how far the task got. */
export function StatusLine({ status }: { status: TaskStatus }) {
  const { at, circle } = DRAWINGS[status]
  return (
    <div className="grid items-center gap-x-8 gap-y-2 sm:grid-cols-[minmax(7rem,1fr)_8.5rem]">
      <span aria-hidden="true" className="relative mx-3.5 block h-8.5">
        <span className="absolute inset-x-0 top-1/2 h-2 -translate-y-1/2 bg-ground" />
        <span className="absolute top-1/2 left-0 h-2 -translate-y-1/2 bg-ink" style={{ width: at }} />
        <span className={`absolute top-1/2 -translate-1/2 ${circle}`} style={{ left: at }} />
      </span>
      <span className="font-bold">{STATUS_LABELS[status]}</span>
    </div>
  )
}
