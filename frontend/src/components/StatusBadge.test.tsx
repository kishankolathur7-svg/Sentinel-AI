import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { TaskStatus } from '../types/api'
import { StatusBadge } from './StatusBadge'

const EXPECTED: Record<TaskStatus, string> = {
  QUEUED: 'Queued',
  RUNNING: 'Running',
  WAITING_APPROVAL: 'Waiting for approval',
  CANCEL_REQUESTED: 'Cancelling',
  SUCCEEDED: 'Succeeded',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
}

test.each(Object.entries(EXPECTED))('%s is shown in words, not only colour', (status, text) => {
  render(<StatusBadge status={status as TaskStatus} />)
  expect(screen.getByText(text)).toBeVisible()
})

test('the symbol is hidden from screen readers', () => {
  render(<StatusBadge status="FAILED" />)
  expect(screen.getByText('✕')).toHaveAttribute('aria-hidden', 'true')
})
