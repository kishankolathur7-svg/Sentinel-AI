import { useSyncExternalStore } from 'react'

function subscribe(onChange: () => void) {
  window.addEventListener('scroll', onChange, { passive: true })
  window.addEventListener('resize', onChange)
  return () => {
    window.removeEventListener('scroll', onChange)
    window.removeEventListener('resize', onChange)
  }
}

/** A small circle in the corner. It stays away on the first screen, where you are already at the top. */
export function BackToTop() {
  const away = useSyncExternalStore(subscribe, () => window.scrollY < window.innerHeight * 0.6)

  return (
    <div className="sticky bottom-0 z-10 h-0">
      <a
        href="#top"
        aria-label="Back to the top of the page"
        className={`back-to-top ${away ? 'back-to-top-away' : ''}`}
      >
        <svg aria-hidden="true" viewBox="0 0 22 22" className="size-5.5 fill-none stroke-ink stroke-4">
          <path d="M11 21V4M3 11L11 3L19 11" />
        </svg>
      </a>
    </div>
  )
}
