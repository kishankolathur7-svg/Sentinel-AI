import { useEffect, useRef, type ReactNode } from 'react'

interface Props {
  title: string
  /** Shown above the heading, for example a link back. */
  before?: ReactNode
  /** One or two sentences below the heading. */
  intro?: string
  action?: ReactNode
  children: ReactNode
}

/** Sets the tab title and moves focus to the heading, so screen readers announce a new page. */
export function Page({ title, before, intro, action, children }: Props) {
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    document.documentElement.scrollTop = 0
  }, [])

  useEffect(() => {
    document.title = `${title} - Sentinel AI`
    heading.current?.focus({ preventScroll: true })
  }, [title])

  return (
    <>
      {before}
      <header className="mb-8 flex flex-wrap items-center justify-between gap-5">
        <div className="min-w-0">
          <h1 ref={heading} tabIndex={-1} className="break-words">
            {title}
          </h1>
          {intro && <p className="mt-3.5 max-w-[46ch] text-lg">{intro}</p>}
        </div>
        {action}
      </header>
      {children}
    </>
  )
}
