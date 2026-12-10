// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { lazy, type ComponentType, type LazyExoticComponent } from 'react'

/**
 * A `React.lazy` component augmented with a `.preload()` method that downloads
 * its chunk ahead of render.
 *
 * `ComponentType<any>` mirrors React's own `lazy<T extends ComponentType<any>>`
 * signature: the generic captures the component type itself (not its props), so
 * prop types are preserved at the JSX call site (e.g.
 * `<TabbedSectionLayout {...config} />` stays type-checked).
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type PreloadableComponent<T extends ComponentType<any>> =
  LazyExoticComponent<T> & {
    /** Warm this route's chunk. Best-effort; safe to call repeatedly. */
    preload: () => Promise<void>
  }

/**
 * Like `React.lazy`, but the returned component also exposes `.preload()`.
 *
 * Calling `.preload()` (on nav-link hover/focus, or during idle — see
 * `route-prefetch.ts`) starts the dynamic `import()` early, so by the time the
 * operator navigates the chunk is already cached and the route renders its own
 * content-mirroring skeleton instead of flashing the generic route Suspense
 * fallback first.
 *
 * The import promise is memoized, so `.preload()` and the eventual lazy render
 * share a single network request. A failed import clears the memo so a later
 * render or preload can retry (transient network error, or a chunk hash
 * invalidated by a mid-session deploy); the render path still surfaces a real
 * import failure to the route error boundary, while `.preload()` stays
 * best-effort and never rejects.
 */
export function lazyWithPreload<T extends ComponentType<any>>( // eslint-disable-line @typescript-eslint/no-explicit-any
  factory: () => Promise<{ default: T }>
): PreloadableComponent<T> {
  let promise: Promise<{ default: T }> | undefined

  const load = (): Promise<{ default: T }> => {
    if (promise === undefined) {
      promise = factory().catch((error: unknown) => {
        promise = undefined
        throw error
      })
    }
    return promise
  }

  const Component = lazy(load) as PreloadableComponent<T>
  Component.preload = (): Promise<void> =>
    load().then(
      () => undefined,
      () => undefined
    )
  return Component
}
