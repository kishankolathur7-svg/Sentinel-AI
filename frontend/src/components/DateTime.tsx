/** The API sends UTC. This shows it in the reader's own time zone. */
export function DateTime({ value }: { value: string }) {
  const text = new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
  return <time dateTime={value}>{text}</time>
}
