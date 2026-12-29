import { useLayoutEffect, type RefObject } from 'react'

/**
 * Animations inside elements marked with `data-play` wait until you scroll to them, then play once.
 * Waiting is only the CSS class "waiting", so without this hook everything simply shows.
 */
export function usePlayOnScroll(page: RefObject<HTMLElement | null>) {
  useLayoutEffect(() => {
    if (!page.current || !window.IntersectionObserver) return

    // A part starts when it is a little above the bottom of the window.
    const edge = Math.round(Math.min(window.innerHeight * 0.12, 100))
    const observer = new IntersectionObserver(
      (entries) => {
        for (const { target, intersectionRatio, boundingClientRect } of entries) {
          const jumpedPast = boundingClientRect.top < 0
          if (intersectionRatio >= 0.35 || jumpedPast) {
            target.classList.remove('waiting')
            observer.unobserve(target)
          }
        }
      },
      { rootMargin: `0px 0px -${edge}px 0px`, threshold: [0, 0.35] },
    )

    for (const part of page.current.querySelectorAll('[data-play]')) {
      if (part.getBoundingClientRect().top > window.innerHeight - edge) {
        part.classList.add('waiting')
        observer.observe(part)
      }
    }
    return () => observer.disconnect()
  }, [page])
}
