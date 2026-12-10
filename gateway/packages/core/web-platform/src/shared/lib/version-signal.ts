// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * version-signal — proactively detect when a NEWER frontend build has been deployed.
 * The proactive counterpart to the *reactive* stale-chunk recovery
 * in `reload-app.ts`.
 *
 * On redeploy, `build.sh` wipes `web-build/` and copies the fresh Vite build, so the
 * content-hashed entry chunk (`assets/index-<hash>.js`) referenced by `index.html`
 * changes. gateway-server serves `index.html` `no-store` (`app.py`), so re-fetching `/`
 * always returns the CURRENT deployed entry hash. Comparing it to the hash THIS tab
 * loaded reveals a new build is live — *before* the operator navigates into a now-deleted
 * lazy chunk.
 *
 * Pure (regex + DOM read) — no fetch, no React — so it unit-tests in the node project.
 */

/** Entry-chunk hash within a script `src` / URL value: `assets/index-<hash>.js`. */
const HASH_IN_URL = /assets\/index-([A-Za-z0-9_-]+)\.js/
/**
 * Entry `<script src="…assets/index-<hash>.js">` within a full `index.html` string.
 * Anchored on `src="` so it ignores `<link rel="modulepreload" href="…index-*.js">` and
 * the hashed CSS `<link href>` (links use `href`, scripts use `src`) — only the entry
 * *script* counts, matching exactly what `getRunningEntryHash` reads from the live
 * document. There are several async `index-*.js` chunks, but only the entry is referenced
 * by a `<script>` in `index.html`. Stateless (no `g` flag).
 */
const ENTRY_SCRIPT_IN_HTML = /src="[^"]*assets\/index-([A-Za-z0-9_-]+)\.js"/

/**
 * Extract the entry-chunk hash (e.g. `"BlJywC9k"`) from a served `index.html` string.
 * Returns `null` when there is no hashed entry `<script>` — the dev `index.html` (entry is
 * `/src/main.tsx`) or unexpected markup. `null` is the fail-safe "no signal" value: a
 * missing/unparseable signal never shows the notice.
 */
export function parseEntryHash(html: string): string | null {
  return ENTRY_SCRIPT_IN_HTML.exec(html)?.[1] ?? null
}

/**
 * The entry-chunk hash THIS tab is running, read from the entry `<script type="module">`
 * in the document. Returns `null` in dev (no hashed entry) or if absent — which makes the
 * whole feature inert in dev. `doc` is injectable for testing without jsdom.
 */
export function getRunningEntryHash(doc: Document = document): string | null {
  const scripts = Array.from(
    doc.querySelectorAll<HTMLScriptElement>('script[type="module"][src]')
  )
  for (const script of scripts) {
    const hash = HASH_IN_URL.exec(script.getAttribute('src') ?? '')?.[1] ?? null
    if (hash) return hash
  }
  return null
}

interface UpdateNoticeInputs {
  /** Entry hash this tab loaded (`null` in dev → never show). */
  readonly runningHash: string | null
  /** Entry hash currently served by the gateway (`null` = no signal yet / fetch failed). */
  readonly latestHash: string | null
  /** True while THIS tab is performing an operator-initiated gateway update. */
  readonly updateInProgress: boolean
  /** Hash the operator already dismissed the notice for (per-tab). */
  readonly dismissedHash: string | null
}

/**
 * Decide whether to show the "A newer version is available" notice. True only when both
 * hashes are known and differ, no operator-initiated update is in flight on this tab, and
 * the operator hasn't already dismissed THIS version (a later build supersedes a dismiss).
 */
export function shouldShowUpdateNotice({
  runningHash,
  latestHash,
  updateInProgress,
  dismissedHash,
}: UpdateNoticeInputs): boolean {
  if (!runningHash || !latestHash) return false
  if (latestHash === runningHash) return false
  if (updateInProgress) return false
  if (dismissedHash === latestHash) return false
  return true
}
