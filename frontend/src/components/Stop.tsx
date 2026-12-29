import type { ReactNode } from 'react'

interface Props {
  /** "ahead" has not happened yet. "turn" waits for a person. */
  look?: 'reached' | 'ahead' | 'turn'
  /** The line ends here instead of going on to the next stop. */
  last?: boolean
  children: ReactNode
}

const CIRCLES = {
  reached: 'left-0 top-0 size-10 border-[9px] border-ink bg-white',
  ahead: 'left-0 top-0 size-10 border-[9px] border-off bg-white',
  turn: '-left-2 -top-1.5 size-14 bg-signal',
}

/** One stop on a vertical line. Use it inside an <ol>. */
export function Stop({ look = 'reached', last = false, children }: Props) {
  return (
    <li className={`relative min-h-10 pl-16 sm:pl-18 ${last ? '' : 'pb-10'}`}>
      {!last && (
        <span aria-hidden="true" className="absolute top-5 -bottom-5 left-[15px] w-2.5 bg-ink" />
      )}
      <span aria-hidden="true" className={`absolute rounded-full ${CIRCLES[look]}`} />
      {children}
    </li>
  )
}
