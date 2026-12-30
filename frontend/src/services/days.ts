/** The start of a day in the reader's own time zone. 0 is today. */
export function daysAgo(days: number) {
  const date = new Date()
  date.setHours(0, 0, 0, 0)
  date.setDate(date.getDate() - days)
  return date
}

export const weekday = (date: Date) => date.toLocaleDateString(undefined, { weekday: 'short' })

/** Both dashboards show the same 7 days: today and the 6 days before. */
export const weekStart = () => daysAgo(6).toISOString()
