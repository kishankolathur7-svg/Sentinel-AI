interface Props {
  /** What the rows have in common, for screen readers. */
  label: string
  rows: { name: string; count: number }[]
}

/** Compares a few numbers. The longest bar is the biggest number. */
export function Bars({ label, rows }: Props) {
  const most = Math.max(...rows.map((row) => row.count), 1)
  return (
    <ul aria-label={label} className="mt-6 space-y-4.5">
      {rows.map(({ name, count }) => (
        <li key={name} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1.75">
          <span>{name}</span>
          <strong>{count.toLocaleString()}</strong>
          <span aria-hidden="true" className="col-span-2 h-2.5 bg-soft">
            <span className="block h-full bg-ink" style={{ width: `${(count / most) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  )
}
