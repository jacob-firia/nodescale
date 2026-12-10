// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from 'react'
import { pickActiveSection } from './pick-active-section'

/**
 * Tracks which settings section is currently in view using scroll position.
 *
 * On each scroll event (throttled via rAF), checks which section headings
 * have scrolled past an activation line 20% down from the container top.
 * The last such section becomes active. A secondary check detects
 * "scrolled to bottom" so the last section is always reachable.
 */
export function useScrollSpy(ids: readonly string[]) {
  const [activeId, setActiveId] = useState(ids[0] ?? '')

  useEffect(() => {
    if (ids.length === 0) return

    const firstEl = document.getElementById(ids[0]!)
    if (!firstEl) return

    // Find the scrollable ancestor
    let scrollTarget: Element | null = null
    let parent = firstEl.parentElement
    while (parent) {
      const { overflowY } = getComputedStyle(parent)
      if (overflowY === 'auto' || overflowY === 'scroll') {
        scrollTarget = parent
        break
      }
      parent = parent.parentElement
    }

    function computeActive() {
      const containerTop = scrollTarget
        ? scrollTarget.getBoundingClientRect().top
        : 0
      const containerHeight = scrollTarget
        ? scrollTarget.clientHeight
        : window.innerHeight
      // Activation line at 20% down from the top of the scroll container
      const activationLine = containerTop + containerHeight * 0.2

      // Sections whose heading has scrolled past the activation line
      const passed = new Set<string>()
      for (const id of ids) {
        const el = document.getElementById(id)
        if (!el) continue
        if (el.getBoundingClientRect().top <= activationLine) {
          passed.add(id)
        }
      }

      const atBottom = isAtBottom(scrollTarget)
      setActiveId(pickActiveSection(ids, passed, atBottom))
    }

    const eventTarget: Element | Window = scrollTarget ?? window

    let ticking = false
    function onScroll() {
      if (!ticking) {
        requestAnimationFrame(() => {
          computeActive()
          ticking = false
        })
        ticking = true
      }
    }

    eventTarget.addEventListener('scroll', onScroll, { passive: true })
    computeActive()

    return () => {
      eventTarget.removeEventListener('scroll', onScroll)
    }
    // ids is expected to be referentially stable for a given set of values
    // (SettingsLayout provides this via useStableIds)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids.join(',')])

  return activeId
}

/** Check if the scroll container (or window) is scrolled to the bottom */
function isAtBottom(scrollTarget: Element | null): boolean {
  const tolerance = 2

  if (!scrollTarget) {
    // Window scroll
    const scrollY = window.scrollY || document.documentElement.scrollTop
    const viewportH = window.innerHeight
    const docH = document.documentElement.scrollHeight
    return scrollY + viewportH >= docH - tolerance
  }

  return (
    scrollTarget.scrollTop + scrollTarget.clientHeight >=
    scrollTarget.scrollHeight - tolerance
  )
}
