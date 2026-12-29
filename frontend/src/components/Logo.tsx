/** The name and its sign. The line takes the colour of the text around it. */
export function Logo() {
  return (
    <span className="inline-flex items-center gap-2.5 text-xl font-bold">
      <svg aria-hidden="true" width="45" height="30" viewBox="0 0 45 30" className="flex-none">
        <path d="M0 15H45" stroke="currentColor" strokeWidth="7" />
        <circle cx="24" cy="15" r="13" className="fill-signal" />
      </svg>
      Sentinel AI
    </span>
  )
}
