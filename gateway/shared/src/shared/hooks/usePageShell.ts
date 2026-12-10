// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router-dom'
import { useIsMobile } from './useIsMobile'
import { useScrollDirection } from './useScrollDirection'

export interface UsePageShellOptions {
  /**
   * Opt into the mobile document-scroll model. When true, on mobile the layout
   * drops its inner scroll container and lets content flow into the document so
   * iOS 26 Safari composites page content behind its translucent toolbars; the
   * collapse-on-scroll header is driven from the window scroller. When false
   * (default) the inner content Box owns the scroll on every breakpoint, exactly
   * as before. Desktop is unaffected either way.
   */
  windowScroll?: boolean
}

/**
 * Encapsulates the L2 section-layout concerns:
 * scroll container ref, scroll-direction tracking, mobile detection, and
 * collapse/height computation.
 *
 * Each L2 layout composes this hook with PageHeader + a scroll Box.
 *
 * Scroll model (when `windowScroll` is opted in):
 * - **Desktop**: the inner content Box (`scrollRef`) is the scroller, capped to
 *   the viewport via `height` (`100dvh`).
 * - **Mobile**: the *document* scrolls — the layout drops its inner scroller and
 *   applies `height` as a `minHeight` so content flows past the viewport. The
 *   returned `windowScroll` flag tells the layout which model to render.
 */
export function usePageShell(
  mobileHeaderHeight = 60,
  options: UsePageShellOptions = {}
) {
  const { windowScroll: optIn = false } = options
  const scrollRef = useRef<HTMLDivElement>(null)
  const isMobile = useIsMobile()
  const { pathname } = useLocation()

  // Window scroll is the mobile document-scroll model; only active when the
  // layout opted in AND we're at a mobile width. Desktop and non-opted-in
  // layouts keep the inner-container scroller.
  const windowScroll = optIn && isMobile
  const scrollDirection = useScrollDirection(scrollRef, {
    useWindow: windowScroll,
  })

  const collapsed = isMobile && scrollDirection === 'down'

  // The document scroller retains scroll position across client navigations
  // (unlike an inner box, which remounts per page), so reset it on each route
  // change while in window-scroll mode.
  useEffect(() => {
    if (windowScroll) window.scrollTo(0, 0)
  }, [pathname, windowScroll])

  // Desktop: full-viewport container, inner box scrolls. Mobile: same value, but
  // the window-scroll layouts apply it as `minHeight` so short pages still fill
  // the viewport while tall pages flow past it into the document scroll.
  const height = isMobile ? `calc(100dvh - ${mobileHeaderHeight}px)` : '100dvh'

  return { scrollRef, collapsed, height, isMobile, windowScroll }
}
