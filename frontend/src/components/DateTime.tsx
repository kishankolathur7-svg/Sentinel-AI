import { daysAgo, weekday } from '../services/days'

/** The API sends UTC. This shows it in the reader's own time zone. */
export function DateTime({ value }: { value: string }) {
  const text = new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  return <time dateTime={value}>{text}</time>
}

/** Shorter: "Today, 10:03", "Mon, 16:20" in the last week, and only the day before that. */
export function ShortDateTime({ value }: { value: string }) {
  const date = new Date(value)
  const time = date.toLocaleTimeString(undefined, { timeStyle: 'short' })
  let text: string
  if (date >= daysAgo(0)) text = `Today, ${time}`
  else if (date >= daysAgo(6)) text = `${weekday(date)}, ${time}`
  else text = date.toLocaleDateString(undefined, { dateStyle: 'medium' })
  return <time dateTime={value}>{text}</time>
}
