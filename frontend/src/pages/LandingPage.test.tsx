import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'

beforeEach(() => {
  vi.spyOn(api, 'getHealth').mockResolvedValue({
    status: 'ok',
    storage: 'memory',
    dev_login_enabled: true,
    auth: null,
  })
  render(
    <MemoryRouter initialEntries={['/']}>
      <App />
    </MemoryRouter>,
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
})

test('visitors see the landing page at the home address', () => {
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('The AI runs.')
})

test('the log in link opens the login page', async () => {
  await userEvent.click(screen.getAllByRole('link', { name: 'Log in' })[0])
  expect(await screen.findByRole('heading', { level: 1, name: 'Log in' })).toBeVisible()
})

test.each([
  ['Approve', 'You approved it.', 'Email sent'],
  ['Reject', 'You rejected it.', 'Nothing sent'],
])('the example shows what happens after %s', async (choice, answer, end) => {
  expect(screen.getByText('Not sent yet')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: choice }))
  expect(screen.getByText(answer)).toBeVisible()
  expect(screen.getByText(end)).toBeVisible()

  await userEvent.click(screen.getByRole('button', { name: 'Try the other choice' }))
  expect(screen.getByText('Not sent yet')).toBeVisible()
})

test('the small circle leads back to the top, but only after you scroll down', () => {
  const circle = screen.getByRole('link', { name: 'Back to the top of the page' })
  expect(circle).toHaveAttribute('href', '#top')
  expect(circle).toHaveClass('back-to-top-away')

  scrollDownTo(2000)
  expect(circle).not.toHaveClass('back-to-top-away')

  scrollDownTo(0)
  expect(circle).toHaveClass('back-to-top-away')
  expect(screen.queryByText('Back to top')).not.toBeInTheDocument()
})

function scrollDownTo(y: number) {
  vi.stubGlobal('scrollY', y)
  act(() => {
    window.dispatchEvent(new Event('scroll'))
  })
}
