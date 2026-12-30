import { useId, type ReactNode } from 'react'
import { daysAgo, weekday } from '../services/days'
import './Cards.css'
import { Icon, type IconName } from './Icon'

interface CardProps {
  title: string
  /** Shown next to the title, for example a filter. */
  action?: ReactNode
  children: ReactNode
}

export function Card({ title, action, children }: CardProps) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="card">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5">
        <h2 id={id}>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

interface NumberProps {
  icon: IconName
  count: number
  name: string
  text: string
  /** Red: the person has to do something. */
  act?: boolean
}

/** The most important numbers, on top of a dashboard. */
export function Numbers({ items }: { items: NumberProps[] }) {
  return (
    <ul aria-label="The most important numbers" className="numbers">
      {items.map(({ icon, count, name, text, act }) => (
        <li key={name} className={act ? 'act' : undefined}>
          <span className="font-sign text-[clamp(3.75rem,5vw,4.5rem)] leading-[0.8] font-extrabold">
            {count.toLocaleString()}
          </span>
          <Icon name={icon} size={24} />
          <strong className="col-span-2 mt-4 text-[1.1875rem] leading-tight">{name}</strong>
          <span className="sub col-span-2 text-base">{text}</span>
        </li>
      ))}
    </ul>
  )
}

/** The card with everything that waits for the person. */
export function ToDo({ items, total = items.length, done }: ToDoProps) {
  const more = total - items.length
  return (
    <Card title="To do">
      {items.length === 0 ? (
        <p className="mt-4">{done}</p>
      ) : (
        <ul className="mt-4.5">
          {items.map(({ id, title, text, action }) => (
            <li key={id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t-2 py-3.5">
              <span aria-hidden="true" className="size-6.5 flex-none rounded-full bg-signal" />
              <div className="min-w-0 flex-[1_1_12rem] wrap-anywhere">
                <strong className="line-clamp-2">{title}</strong>
                <span className="text-muted">{text}</span>
              </div>
              {action}
            </li>
          ))}
        </ul>
      )}
      {more > 0 && <p className="border-t-2 pt-3.5">And {more.toLocaleString()} more.</p>}
    </Card>
  )
}

interface ToDoProps {
  items: ToDoItem[]
  /** How many there are, if `items` holds only the first ones. */
  total?: number
  /** Shown when there is nothing to do. */
  done: string
}

export interface ToDoItem {
  id: string
  title: string
  text: string
  action?: ReactNode
}

/** One bar for each of the last 7 days. The last one is today. */
export function DayBars({ counts }: { counts: number[] }) {
  const most = Math.max(...counts, 1)
  return (
    <ul aria-label="Tasks each day" className="mt-auto flex h-57 pt-5">
      {counts.map((count, index) => {
        const ago = counts.length - 1 - index
        return (
          <li key={ago} className="flex flex-1 flex-col items-center justify-end">
            <strong>{count.toLocaleString()}</strong>
            <span
              aria-hidden="true"
              className="mt-1 w-6 rounded-t-sm bg-ink"
              style={{ height: `${(count / most) * 9}rem` }}
            />
            <span className="self-stretch border-t-2 pt-2 text-center text-base">
              {ago === 0 ? 'Today' : weekday(daysAgo(ago))}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

interface Part {
  name: string
  count: number
  color: string
}

const RADIUS = 70
const AROUND = 2 * Math.PI * RADIUS
const GAP = 5

/** Parts of a whole as a ring. The list next to it says the same in words. */
export function Donut({ label, parts, empty }: { label: string; parts: Part[]; empty: string }) {
  const total = parts.reduce((sum, part) => sum + part.count, 0)
  if (total === 0) return <p className="mt-4">{empty}</p>

  const shown = parts.filter((part) => part.count > 0)
  const gap = shown.length > 1 ? GAP : 0
  const arcs = shown.map((part, index) => {
    const before = shown.slice(0, index).reduce((sum, { count }) => sum + count, 0)
    // A very small part still has to be visible.
    const length = Math.max((AROUND * part.count) / total - gap, 2)
    return { ...part, length, start: (AROUND * before) / total }
  })
  return (
    <div className="mt-5.5 flex flex-wrap items-center gap-x-6 gap-y-5">
      <svg aria-hidden="true" width="150" height="150" viewBox="0 0 180 180">
        <g transform="rotate(-90 90 90)" fill="none" strokeWidth="26">
          {arcs.map(({ name, color, length, start }) => (
            <circle
              key={name}
              cx="90"
              cy="90"
              r={RADIUS}
              stroke={color}
              strokeDasharray={`${length} ${AROUND - length}`}
              strokeDashoffset={-start}
            />
          ))}
        </g>
        <text
          x="90"
          y="92"
          textAnchor="middle"
          dominantBaseline="central"
          className="fill-ink font-sign font-extrabold"
          fontSize={total < 1000 ? 62 : 40}
        >
          {total.toLocaleString()}
        </text>
      </svg>
      <ul aria-label={label} className="flex-[1_1_9.5rem]">
        {shown.map(({ name, count, color }) => (
          <li key={name} className="flex items-center gap-2.5 py-1.75">
            <span
              aria-hidden="true"
              className="size-4 flex-none rounded-full"
              style={{ background: color }}
            />
            {name}
            <strong className="ml-auto">{count.toLocaleString()}</strong>
          </li>
        ))}
      </ul>
    </div>
  )
}

/** The mark before a row: done, still busy, stopped, or red when the person has to act. */
export type Mark = 'done' | 'busy' | 'stopped' | 'act'

interface RowProps {
  mark: Mark
  when: ReactNode
  title: string
  children: ReactNode
  link: ReactNode
}

/** One line in a list of things that happened. Use it inside a <ul>. */
export function Row({ mark, when, title, children, link }: RowProps) {
  return (
    <li className={`row ${mark}`}>
      <span className="text-muted">{when}</span>
      <div className="min-w-0 wrap-anywhere">
        <strong className="line-clamp-2 text-lg leading-snug">{title}</strong>
        {children}
      </div>
      {link}
    </li>
  )
}

/** Someone's first letter in a circle. */
export function Face({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="grid size-11 flex-none place-items-center rounded-full bg-ink font-bold text-white"
    >
      {[...name.trim()][0]?.toUpperCase()}
    </span>
  )
}
