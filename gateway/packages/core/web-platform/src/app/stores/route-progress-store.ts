// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Route Progress Store
 *
 * Tracks whether a code-split route chunk is currently loading, so the overlay
 * `RouteProgressBar` can show a thin top bar during the brief "the page's JS is
 * downloading" phase.
 *
 * The signal comes from the route Suspense fallback (`RouteChunkPending` in
 * `app.route-utils.tsx`): it calls `start()` on mount and `done()` on unmount.
 * Because the router nests Suspense boundaries (a section layout chunk, then the
 * page chunk), more than one fallback can be mounted at once — so this is a
 * ref-count, not a boolean. `active` is true while any chunk is pending.
 *
 * When the count returns to zero we keep `active` true for a short trailing
 * delay and cancel it if a new chunk starts within that window. That coalesces
 * the sequential layout-then-page loads into one continuous bar instead of a
 * flicker between them.
 */

import { create } from 'zustand'

/** How long to keep the bar visible after the last chunk resolves, to coalesce
 * back-to-back (layout → page) chunk loads. */
const TRAILING_HIDE_MS = 200

interface RouteProgressState {
  /** True while one or more route chunks are loading (or within the trailing window). */
  active: boolean
  /** Number of route Suspense fallbacks currently mounted. Internal. */
  pending: number
  /** A route chunk started loading (Suspense fallback mounted). */
  start: () => void
  /** A route chunk finished loading (Suspense fallback unmounted). */
  done: () => void
}

let hideTimer: ReturnType<typeof setTimeout> | undefined

export const useRouteProgressStore = create<RouteProgressState>()(
  (set, get) => ({
    active: false,
    pending: 0,
    start: () => {
      if (hideTimer !== undefined) {
        clearTimeout(hideTimer)
        hideTimer = undefined
      }
      set(state => ({ pending: state.pending + 1, active: true }))
    },
    done: () => {
      const pending = Math.max(0, get().pending - 1)
      set({ pending })
      if (pending === 0) {
        if (hideTimer !== undefined) clearTimeout(hideTimer)
        hideTimer = setTimeout(() => {
          hideTimer = undefined
          // Only hide if nothing started loading again during the trailing window.
          if (get().pending === 0) set({ active: false })
        }, TRAILING_HIDE_MS)
      }
    },
  })
)
