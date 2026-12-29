import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import type { TaskStatus } from '../types/api'
import { StatusLine } from './StatusLine'

const EXPECTED: Record<TaskStatus, string> = {
  QUEUED: 'Queued',
  RUNNING: 'Running',
  WAITING_APPROVAL: 'Waiting for you',
  CANCEL_REQUESTED: 'Cancelling',
  SUCCEEDED: 'Finished',
  FAILED: 'Failed',
  CANCELLED: 'Cancelled',
}

test.each(Object.entries(EXPECTED))('%s is shown in words, not only as a drawing', (status, text) => {
  render(<StatusLine status={status as TaskStatus} />)
  expect(screen.getByText(text)).toBeVisible()
})

test('the drawing is hidden from screen readers', () => {
  const { container } = render(<StatusLine status="FAILED" />)
  expect(container.querySelector('[aria-hidden="true"]')).not.toBeNull()
})
