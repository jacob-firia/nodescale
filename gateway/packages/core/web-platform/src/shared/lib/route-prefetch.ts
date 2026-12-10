// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Route-prefetch seam.
 *
 * A rail warms a destination's code-split chunk on hover/focus,
 * but the route table it would need to do that lives in the *app* layer
 * (its prefetcher references the app router's lazy routes). The platform never
 * imports from an app, so the app registers its prefetcher here at bootstrap
 * and core calls through this indirection.
 *
 * The default is a no-op, so a shell that never registers one (the demo app)
 * simply doesn't pre-warm chunks: prefetching is best-effort by design, and a
 * missing mapping only means that destination falls back to the normal loading
 * path.
 */

type RoutePrefetcher = (to: string) => void

const noop: RoutePrefetcher = () => {}

let prefetcher: RoutePrefetcher = noop

/** Called once by the app shell at bootstrap with its route-table-aware impl. */
export function setRoutePrefetcher(fn: RoutePrefetcher): void {
  prefetcher = fn
}

/** Test/teardown hook — restores the inert default. */
export function resetRoutePrefetcher(): void {
  prefetcher = noop
}

/** Warm the chunk for `to`, if the shell registered a prefetcher. */
export function prefetchRoute(to: string): void {
  prefetcher(to)
}
