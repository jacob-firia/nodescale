// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * App reload helpers — a reload that keeps the base path, plus stale-chunk
 * (deploy-skew) recovery.
 *
 * When a built gateway is redeployed, `build.sh` wipes `web-build/` and copies the
 * fresh build, so the previous content-hashed JS chunks are deleted. An already-open
 * tab still references the old chunk filenames; navigating to a not-yet-loaded lazy
 * route then fetches a 404 chunk and Vite fires `vite:preloadError`. The recovery is
 * a full reload — the `no-store` index.html picks up the new hashes — but a *bare*
 * `window.location.reload()` loses a framed console's base path. See `reloadApp()`.
 */

import {
  stripBasePath,
  useEmbeddingStore,
  withBasePath,
} from '../../app/stores/embedding-store'

/**
 * Reload the app in place, under the embedding's base path.
 *
 * A host page that serves the console under a base path (`/gw/abc`) may show it
 * at an address without one, and a bare `window.location.reload()` would then
 * load the host page's own app in the frame. So with a base path the reload
 * rebuilds `{basePath}{path}{search}`; the query string goes with it, so the
 * product's detection sees the same frame on the fresh load. `stripBasePath`
 * keeps it idempotent when the address still carries the prefix. With no base
 * path — a console on its own, or a frame with none — it just reloads.
 */
export function reloadApp(): void {
  const { basePath } = useEmbeddingStore.getState()
  if (basePath) {
    const { pathname, search } = window.location
    window.location.href = `${withBasePath(stripBasePath(pathname) ?? pathname)}${search}`
    return
  }
  window.location.reload()
}

/**
 * sessionStorage loop-guard for `attemptChunkReload`. Per-tab (not localStorage)
 * because deploy-skew is per-tab; the stamp survives the reload itself and clears
 * when the tab closes.
 */
const RELOAD_GUARD_KEY = 'vite-preload-reload-at'
const RELOAD_GUARD_WINDOW_MS = 10_000

/**
 * Reload once to recover from a stale chunk, guarding against an infinite loop when
 * the chunk is genuinely missing (a reload can't fix a truly-deleted asset, so we
 * must not keep reloading). Returns:
 *  - `'reloading'` — guard was clear; stamped and triggered `reloadApp()` (the page
 *    is about to unload).
 *  - `'blocked'` — a reload happened < `RELOAD_GUARD_WINDOW_MS` ago; the caller should
 *    surface a manual recovery affordance instead.
 */
export function attemptChunkReload(): 'reloading' | 'blocked' {
  try {
    const raw = sessionStorage.getItem(RELOAD_GUARD_KEY)
    const last = raw ? Number(raw) : NaN
    if (Number.isFinite(last) && Date.now() - last < RELOAD_GUARD_WINDOW_MS) {
      return 'blocked'
    }
    sessionStorage.setItem(RELOAD_GUARD_KEY, String(Date.now()))
  } catch {
    // sessionStorage unavailable (private mode / disabled). Without the guard we
    // can't dedup, but a single recovery reload is still the right call.
  }
  reloadApp()
  return 'reloading'
}

/**
 * Heuristic: is this error a failed dynamic-import / chunk load (deploy skew)?
 * Matches the browser/Vite message variants across engines. Deliberately permissive
 * — a false positive only offers a harmless "Reload" affordance.
 */
export function isChunkLoadError(error: unknown): boolean {
  if (!(error instanceof Error)) return false
  if (error.name === 'ChunkLoadError') return true
  return /dynamically imported module|failed to fetch dynamically imported|error loading dynamically imported|importing a module script failed|preload/i.test(
    error.message
  )
}
