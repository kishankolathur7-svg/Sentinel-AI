import { render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import { usePlayOnScroll } from './usePlayOnScroll'

let report: (entry: Partial<IntersectionObserverEntry>) => void
const unobserve = vi.fn()

function fakeObserver() {
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: (entries: unknown[]) => void) {
        report = (entry) => callback([entry])
      }
      observe() {}
      unobserve = unobserve
      disconnect() {}
    },
  )
}

function placeAt(top: number) {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, top, 100, 100))
}

function Example() {
  const page = useRef<HTMLDivElement>(null)
  usePlayOnScroll(page)
  return (
    <div ref={page}>
      <p data-play>Part</p>
    </div>
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
  unobserve.mockClear()
})

test('a part below the screen waits, then plays once when you reach it', () => {
  fakeObserver()
  placeAt(5000)
  render(<Example />)
  const part = screen.getByText('Part')
  expect(part).toHaveClass('waiting')

  report({ target: part, intersectionRatio: 0.1, boundingClientRect: new DOMRect(0, 700, 100, 100) })
  expect(part).toHaveClass('waiting')

  report({ target: part, intersectionRatio: 0.5, boundingClientRect: new DOMRect(0, 600, 100, 100) })
  expect(part).not.toHaveClass('waiting')
  expect(unobserve).toHaveBeenCalledWith(part)
})

test('a part that you jumped past does not stay hidden', () => {
  fakeObserver()
  placeAt(5000)
  render(<Example />)
  const part = screen.getByText('Part')
  report({ target: part, intersectionRatio: 0, boundingClientRect: new DOMRect(0, -300, 100, 100) })
  expect(part).not.toHaveClass('waiting')
})

test('a part that is already on the screen does not wait', () => {
  fakeObserver()
  placeAt(100)
  render(<Example />)
  expect(screen.getByText('Part')).not.toHaveClass('waiting')
})

test('nothing is hidden in a browser that cannot watch scrolling', () => {
  vi.stubGlobal('IntersectionObserver', undefined)
  placeAt(5000)
  render(<Example />)
  expect(screen.getByText('Part')).not.toHaveClass('waiting')
})
