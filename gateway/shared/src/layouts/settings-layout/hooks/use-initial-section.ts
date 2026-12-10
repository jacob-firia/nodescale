// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect } from 'react'

/** How long the scroll follows the section while the page around it loads. */
export const MAX_FOLLOW_MS = 15000

/** How often the section's place on the page is checked while following it. */
export const CHECK_MS = 200

/** The section's distance from the top of the page's content. */
function placeOf(el: HTMLElement): number {
  let top = 0
  for (
    let at: HTMLElement | null = el;
    at;
    at = at.offsetParent as HTMLElement | null
  ) {
    top += at.offsetTop
  }
  return top
}

/**
 * Brings the section a link named into view when the page opens, as a deep
 * link into one long settings page (`/settings/mesh` showing the Mesh section).
 *
 * The cards above the section load their own data and grow as they do, which
 * pushes the section down (or up, when a card swaps its placeholder for a
 * shorter error) after the first scroll. So the section's place is checked a
 * few times a second, and it is scrolled to again whenever it has moved, for
 * the first seconds after the page opens (on a slow gateway the cards above
 * can still be loading long after the first paint). It never moves the page
 * after the person has scrolled, typed or touched it: the page must not move
 * under someone who is already reading it.
 *
 * The section's place is read directly rather than by watching the page's
 * size, because what scrolls differs by width: on a desktop an inner region
 * scrolls while the window keeps one size, and the layout can replace the
 * section's container as it settles on a width.
 */
export function useInitialSection(id: string | undefined): void {
  useEffect(() => {
    if (!id) return
    let settled = false
    let last: number | null = null

    const stop = (): void => {
      settled = true
    }
    const check = (): void => {
      if (settled) return
      const el = document.getElementById(id)
      if (!el) return
      const place = placeOf(el)
      if (place === last) return
      last = place
      el.scrollIntoView({ block: 'start' })
    }

    check()
    const ticks = window.setInterval(() => {
      if (settled) window.clearInterval(ticks)
      else check()
    }, CHECK_MS)
    const cap = window.setTimeout(stop, MAX_FOLLOW_MS)
    const events = ['wheel', 'touchstart', 'keydown', 'pointerdown'] as const
    for (const name of events) {
      window.addEventListener(name, stop, { passive: true, once: true })
    }

    return () => {
      window.clearInterval(ticks)
      window.clearTimeout(cap)
      for (const name of events) window.removeEventListener(name, stop)
    }
  }, [id])
}
