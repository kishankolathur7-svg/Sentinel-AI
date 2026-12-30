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

test('every LinkedIn bubble opens the page of that person in a new tab', () => {
  const links = screen.getAllByRole('link', { name: /on LinkedIn/ })
  expect(links.map((link) => [link.getAttribute('aria-label'), link.getAttribute('href')])).toEqual(
    [
      ['K RANGA VENKATA SAI', 'kumpati-ranga-venkata-sai-39a304380'],
      ['K VENKY KISHAN', 'venkey-kolathur-19b40137b'],
      ['K S CHAARUSEELAN', 'chaaru-seelan-65538a311'],
      ['A JUNESH SRAVAN', 'arige-junesh-sravan-1444423a5'],
      ['P SAI VARSHITH', 'sai-varshith-prathipati-2007oct2'],
    ].map(([name, page]) => [
      `${name} on LinkedIn (opens a new tab)`,
      `https://www.linkedin.com/in/${page}/`,
    ]),
  )
  for (const link of links) expect(link).toHaveAttribute('target', '_blank')
})

test('the GitHub bubbles open the right accounts', () => {
  const links = screen.getAllByRole('link', { name: /on GitHub/ })
  expect(links.map((link) => [link.getAttribute('aria-label'), link.getAttribute('href')])).toEqual(
    [
      ['K RANGA VENKATA SAI on GitHub (opens a new tab)', 'https://github.com/RangaVenkataSai'],
      ['K VENKY KISHAN on GitHub (opens a new tab)', 'https://github.com/kishankolathur7-svg'],
      ['K S CHAARUSEELAN on GitHub (opens a new tab)', 'https://github.com/chaaru-hub'],
      ['A JUNESH SRAVAN on GitHub (opens a new tab)', 'https://github.com/juneshsravan'],
      [
        'P SAI VARSHITH on GitHub (opens a new tab)',
        'https://github.com/saivarshithprathipati1-ship-it',
      ],
    ],
  )
})
