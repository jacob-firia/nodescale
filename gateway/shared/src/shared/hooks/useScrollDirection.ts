// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useRef, useState } from 'react'

type ScrollDirection = 'up' | 'down' | null

interface UseScrollDirectionOptions {
  /** Minimum scroll distance before direction changes (prevents jitter). Default: 10 */
  threshold?: number
  /**
   * Track the window/document scroll instead of the `ref` element (the ref is
   * ignored in this mode). Mobile L2 layouts scroll the *document* — so iOS 26
   * Safari composites page content behind its translucent toolbars — and drive
   * their collapse-on-scroll header from the window scroller.
   */
  useWindow?: boolean
}

/** What the person does to scroll; a scroll before any of them was the page's own. */
const PERSON_EVENTS = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const

/**
 * Tracks scroll direction on a referenced element, or on the window when
 * `useWindow` is set. Returns 'up', 'down', or null (initial state).
 *
 * Only the person's scrolling counts. Until they wheel, touch, press a key or
 * click, a scroll is the page's own (a link that opens on one section scrolls
 * it into view) and only moves the baseline: a header that hides on scrolling
 * down would otherwise hide as the page opens, before anyone has read it.
 */
export function useScrollDirection(
  ref: React.RefObject<HTMLElement | null>,
  options?: UseScrollDirectionOptions
): ScrollDirection {
  const { threshold = 10, useWindow = false } = options ?? {}
  const [direction, setDirection] = useState<ScrollDirection>(null)
  const lastScrollTop = useRef(0)
  const lastDirection = useRef<ScrollDirection>(null)
  const personActed = useRef(false)

  // Read the live scroll position + scrollable range from whichever scroller is
  // active. Clamp the reading to the range — iOS rubber-band overscroll reports
  // positions outside it, and those excursions are not user intent. Returns null
  // only when a ref scroller has not mounted yet.
  const readScroll = useCallback((): {
    scrollTop: number
    maxScroll: number
  } | null => {
    if (useWindow) {
      const doc = document.documentElement
      const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight)
      const scrollTop = Math.min(Math.max(0, window.scrollY), maxScroll)
      return { scrollTop, maxScroll }
    }
    const el = ref.current
    if (!el) return null
    const maxScroll = Math.max(0, el.scrollHeight - el.clientHeight)
    const scrollTop = Math.min(Math.max(0, el.scrollTop), maxScroll)
    return { scrollTop, maxScroll }
  }, [ref, useWindow])

  const handleScroll = useCallback(() => {
    const reading = readScroll()
    if (!reading) return
    const { scrollTop, maxScroll } = reading

    if (!personActed.current) {
      lastScrollTop.current = scrollTop
      return
    }

    // Clamp compensation: when the active scroller's content shrinks mid-scroll
    // (the header this direction drives collapses — enlarging the sibling scroll
    // box on desktop, or shrinking documentElement.scrollHeight on the mobile
    // window scroller), the browser clamps the scroll position down and fires a
    // scroll event the user didn't cause. Re-basing the recorded position onto
    // the new range makes a pure clamp net to delta 0 — without this, the clamp
    // echo reads as "scrolling up", re-expands the header, and the cycle repeats
    // as a visible bounce at the bottom of the page.
    if (lastScrollTop.current > maxScroll) {
      lastScrollTop.current = maxScroll
    }

    const delta = scrollTop - lastScrollTop.current

    if (Math.abs(delta) < threshold) return

    const newDirection: ScrollDirection = delta > 0 ? 'down' : 'up'

    if (newDirection !== lastDirection.current) {
      lastDirection.current = newDirection
      setDirection(newDirection)
    }

    lastScrollTop.current = scrollTop
  }, [readScroll, threshold])

  useEffect(() => {
    const acted = (): void => {
      personActed.current = true
    }
    for (const name of PERSON_EVENTS) {
      window.addEventListener(name, acted, { passive: true, capture: true })
    }
    return () => {
      for (const name of PERSON_EVENTS) {
        window.removeEventListener(name, acted, { capture: true })
      }
    }
  }, [])

  useEffect(() => {
    const target: Window | HTMLElement | null = useWindow ? window : ref.current
    if (!target) return

    target.addEventListener('scroll', handleScroll, { passive: true })
    return () => target.removeEventListener('scroll', handleScroll)
  }, [ref, handleScroll, useWindow])

  return direction
}
