// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useEffect, useRef, useState } from 'react'
import { useReducedMotion } from './useReducedMotion'

interface UseFloatingHeaderScrollOptions {
  scrollContainer: HTMLElement | null
  headerEl: HTMLElement | null
  prefixEl: HTMLElement | null
  enabled: boolean
  /** When true, the prefix zone stays pinned instead of collapsing on scroll. */
  stickyPrefix?: boolean | undefined
  /**
   * Controls how the prefix zone collapses:
   * - `'top-only'`: prefix is tied to scrollTop — only visible at the top of the list.
   * - `'direction'` (default): prefix hides on scroll-down and reappears on scroll-up, anywhere in the list.
   */
  prefixMode?: 'top-only' | 'direction' | undefined
}

/**
 * Scroll-linked floating header with prefix-zone collapse.
 *
 * - **Prefix zone**: collapses on scroll. Two modes available:
 *   - `top-only`: tied to scrollTop — only visible at the very top.
 *   - `direction` (default): hides on scroll-down, reappears on scroll-up (anywhere).
 *   Can be pinned entirely with `stickyPrefix: true`.
 * - **Primary zone**: always visible (pinned).
 *
 * The scroll container is expected to be absolutely positioned with no `top`
 * set in JSX — this hook manages `scrollContainer.style.top` directly so the
 * scroll zone always starts at the bottom edge of the visible header.
 *
 * All per-frame work is done via direct DOM mutation (no React state on scroll).
 * React state is only used for `headerHeight` (updated on resize).
 *
 * Geometry rules that keep the bottom of the list stable:
 * - Every transform/top write goes through one `syncGeometry()`, so a
 *   translated header over an un-offset scroll zone is impossible.
 * - The scroll handler is clamp-compensated: hiding the prefix raises the
 *   zone's `top`, which grows the zone and shrinks its max scroll offset, so
 *   at the very bottom the browser clamps scrollTop and fires an echo event
 *   the user didn't cause. Re-basing onto the clamped range makes that echo
 *   net to zero instead of reading as an up-scroll that pops the prefix back.
 */
export function useFloatingHeaderScroll({
  scrollContainer,
  headerEl,
  prefixEl,
  enabled,
  stickyPrefix = false,
  prefixMode = 'direction',
}: UseFloatingHeaderScrollOptions): number | undefined {
  const reducedMotion = useReducedMotion()
  const [headerHeight, setHeaderHeight] = useState<number | undefined>(
    undefined
  )

  // Mutable refs for scroll handler — never trigger React renders
  const lastScrollTop = useRef(0)
  const prefixOffset = useRef(0)
  const prefixHeight = useRef(0)
  const headerHeightRef = useRef(0)

  // Single writer for the transform/top pair.
  const syncGeometry = useCallback(() => {
    const offset = prefixOffset.current
    if (headerEl) {
      headerEl.style.transform = offset === 0 ? '' : `translateY(${-offset}px)`
    }
    if (scrollContainer) {
      scrollContainer.style.top = `${headerHeightRef.current - offset}px`
    }
  }, [headerEl, scrollContainer])

  /** Current scroll position clamped to the scrollable range. */
  const clampedScrollTop = useCallback(() => {
    if (!scrollContainer) return 0
    const maxScroll = Math.max(
      0,
      scrollContainer.scrollHeight - scrollContainer.clientHeight
    )
    return Math.min(Math.max(0, scrollContainer.scrollTop), maxScroll)
  }, [scrollContainer])

  // --- Resize observer: track prefix + primary heights ---
  useEffect(() => {
    if (!enabled || !headerEl) {
      setHeaderHeight(undefined)
      return
    }

    const targets: HTMLElement[] = [headerEl]
    if (prefixEl) targets.push(prefixEl)

    const measure = () => {
      prefixHeight.current = prefixEl?.offsetHeight ?? 0
      const h = headerEl.offsetHeight
      headerHeightRef.current = h
      setHeaderHeight(h)
      // Keep scroll container in sync when header resizes
      syncGeometry()
    }

    measure()

    const ro = new ResizeObserver(measure)
    for (const t of targets) ro.observe(t)
    return () => ro.disconnect()
  }, [enabled, headerEl, prefixEl, syncGeometry])

  // --- Scroll handler: direct DOM writes via syncGeometry ---
  useEffect(() => {
    if (!enabled || !scrollContainer || !headerEl) return

    // Reduced motion or sticky prefix: header stays fully visible. Zero the
    // offset (not just the styles) so nothing downstream can resurrect a
    // stale translation.
    if (reducedMotion || stickyPrefix) {
      prefixOffset.current = 0
      syncGeometry()
      return
    }

    const handleScroll = () => {
      const maxScroll = Math.max(
        0,
        scrollContainer.scrollHeight - scrollContainer.clientHeight
      )
      const scrollTop = Math.min(
        Math.max(0, scrollContainer.scrollTop),
        maxScroll
      )
      // Clamp compensation (same scheme as useScrollDirection): a pure
      // browser clamp after our own `top` write nets to delta 0.
      if (lastScrollTop.current > maxScroll) {
        lastScrollTop.current = maxScroll
      }
      const delta = scrollTop - lastScrollTop.current
      lastScrollTop.current = scrollTop

      if (prefixMode === 'direction') {
        // Direction-linked: hides on scroll-down, reappears on scroll-up
        if (delta > 0) {
          prefixOffset.current = Math.min(
            prefixOffset.current + delta,
            prefixHeight.current
          )
        } else if (delta < 0) {
          prefixOffset.current = Math.max(prefixOffset.current + delta, 0)
        }
      } else {
        // Top-only: 1:1 with scrollTop, only visible near top
        prefixOffset.current = Math.min(scrollTop, prefixHeight.current)
      }

      syncGeometry()
    }

    // Initialise from current scroll position (e.g. after page nav)
    lastScrollTop.current = clampedScrollTop()
    prefixOffset.current = Math.min(lastScrollTop.current, prefixHeight.current)
    syncGeometry()

    scrollContainer.addEventListener('scroll', handleScroll, { passive: true })
    return () => scrollContainer.removeEventListener('scroll', handleScroll)
  }, [
    enabled,
    scrollContainer,
    headerEl,
    reducedMotion,
    stickyPrefix,
    prefixMode,
    syncGeometry,
    clampedScrollTop,
  ])

  return enabled ? headerHeight : undefined
}
