// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { useRouteProgressStore } from '../../app/stores/route-progress-store'
import classes from './route-progress-bar.module.css'

/**
 * Thin top progress bar shown while a code-split route chunk is loading.
 *
 * Rendered as a `position: fixed` overlay at the very top of the viewport, so it
 * occupies no layout space and never shifts page content. Reads the
 * route-progress store and renders nothing when idle. The indeterminate slide
 * animation is gated by `prefers-reduced-motion` in the CSS module (a static bar
 * still conveys "loading"; motion is gated but never auto-stopped, matching the
 * skeleton system).
 *
 * Mounted once in the app shell (`app.layout.tsx`). Replaces the generic
 * `PageSkeleton` route fallback for in-shell navigation; `PageSkeleton` now
 * serves only the pre-shell cold start (auth-guard + settings-bootstrap).
 */
export function RouteProgressBar(): ReactElement | null {
  const active = useRouteProgressStore(state => state.active)
  if (!active) return null
  return (
    <div
      className={classes.bar}
      role="progressbar"
      aria-busy="true"
      aria-label="Loading page"
    >
      <div className={classes.indicator} />
    </div>
  )
}
