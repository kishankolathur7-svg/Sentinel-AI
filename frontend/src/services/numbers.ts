import type { DocumentStatus } from '../types/api'

export const sum = (numbers: number[]) => numbers.reduce((total, number) => total + number, 0)

/** Files by status, for the ring on a dashboard. */
export const fileParts = (documents: Partial<Record<DocumentStatus, number>>) => [
  { name: 'Ready', count: documents.READY ?? 0, color: 'var(--color-ink)' },
  { name: 'Not readable', count: documents.FAILED ?? 0, color: 'var(--color-grey)' },
  { name: 'Not read yet', count: documents.UNREAD ?? 0, color: 'var(--color-soft)' },
]
