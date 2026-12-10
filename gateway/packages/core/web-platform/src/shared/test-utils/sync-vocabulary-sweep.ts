// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The frontend half of the sync-state vocabulary gate, as a sweep.
 *
 * The backend has a parity test that stops its two enums drifting apart. This
 * is the same idea one layer out: no web source may name a state the backend
 * does not have, or judge sync confidence on the client (the server judges
 * it), because a hand-written mirror is invisible when the backend adds,
 * renames or drops a state. A stale hand-written allowlist renders live sync
 * states as "untracked".
 *
 * Every package that renders sync state runs this sweep over its own source.
 * Derive from `SyncStatusEnum` (generated) or from `sync-status.display`.
 */

import { existsSync, globSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

/**
 * State names the backend does not have. Unlike the live members these words
 * have no innocent use anywhere in the web source, so a single mention is a
 * finding — no "two together in one literal run" heuristic needed.
 *
 * This list is what makes the sweep able to discriminate at all. Looking for
 * two *live* members enumerated together does not work, because the live
 * vocabulary has no distinctive words: `synced`/`pending`/`sent`/`error`/`offline` are ordinary English and collide
 * with at least three unrelated vocabularies — TanStack Query's
 * `'pending' | 'error' | 'success'`, the node icon states, and the
 * firmware rollout statuses. A heuristic that looks for the live members flags
 * some 20 files, nearly none of which restate anything about sync. So the sweep
 * asserts the exact thing it can assert exactly, and the job of catching a
 * stale enumeration of the *live* vocabulary falls to the typed maps in
 * `sync-status.display`: `Record<SyncStatus, …>` fails the build on a missing
 * or misspelled key, and its test catches a key the compiler was talked out of
 * checking.
 */
export const RETIRED = [
  'awaiting_verify',
  'out_of_sync',
  'drift_detected',
  'drift_unrecoverable',
]

/**
 * Files allowed to spell out the vocabulary, by their path under the swept
 * root: the generated client, the shared display module that gives each state
 * its words, and the gate itself (this file and the web platform's test of the
 * display module).
 */
const AUTHORITATIVE = [
  'shared/api/generated/types.gen.ts',
  'shared/api/generated/zod.gen.ts',
  'shared/api/generated/client.gen.ts',
  'shared/lib/sync-status.display.ts',
  'shared/lib/sync-status.vocabulary.test.ts',
  'shared/test-utils/sync-vocabulary-sweep.ts',
]

/** The gate's own files, which name the confidence model to forbid it. */
const THE_GATE = [
  'shared/lib/sync-status.vocabulary.test.ts',
  'shared/test-utils/sync-vocabulary-sweep.ts',
]

/** The sweep over one package's source; `root` is the package's `src/`. */
export function describeSyncVocabularySweep(root: string): void {
  /** Every sweepable source file, with the path the exemption lists name it by. */
  function allFiles(): { rel: string; path: string }[] {
    // withFileTypes because a directory can be named like a source file and
    // this glob would happily hand it over: the browser tier writes its
    // baselines to `__screenshots__/<name>.browser.test.tsx/`, a *directory*
    // matching `**/*.tsx`. Reading it throws EISDIR, and the failure surfaces
    // here — on a vocabulary test that has nothing to do with it — for anyone
    // who has run the browser tier. The PNGs inside are gitignored, so the
    // directories are invisible to `git status` and the cause is not obvious.
    return globSync('**/*.{ts,tsx}', { cwd: root, withFileTypes: true })
      .filter(entry => entry.isFile())
      .map(entry => {
        const path = join(entry.parentPath, entry.name)
        return { rel: relative(root, path).split('\\').join('/'), path }
      })
  }

  /** The files whose text matches `pattern`, each with what matched. */
  function offenders(pattern: RegExp, exempt: readonly string[]): string[] {
    const found: string[] = []
    for (const { rel, path } of allFiles()) {
      if (exempt.includes(rel)) continue
      const match = pattern.exec(readFileSync(path, 'utf8'))
      if (match) found.push(`${rel}: ${match[1]}`)
    }
    return found
  }

  describe('the sync-state vocabulary in source', () => {
    it('can still see the source it claims to sweep', () => {
      // A sweep that has quietly lost its subject reports exactly what a clean
      // one does: finding no offender in a quarter of the tree looks identical
      // to finding none in all of it. So the reach is asserted, against a root
      // that resolves but holds no source.
      expect(existsSync(root), `${root} does not exist`).toBe(true)
      expect(allFiles().length, `${root} holds no source`).toBeGreaterThan(0)
    })

    it('names no retired sync state anywhere in the source tree', () => {
      // Single- and double-quoted only. Backticks are excluded deliberately:
      // here a backticked retired name is markdown emphasis inside a comment
      // explaining why the state went away, and that explanation is the thing
      // a future reader most wants. Banning the *value* should not ban the
      // *history*. A single-word template literal used as an enum value is the
      // theoretical miss, and it is not a shape anything here uses.
      const found = offenders(
        new RegExp(`['"](${RETIRED.join('|')})['"]`),
        AUTHORITATIVE
      )
      expect(
        found,
        'retired sync states still named in source — these no longer exist on ' +
          'SyncStatusEnum:\n  ' +
          found.join('\n  ')
      ).toEqual([])
    })

    it('leaves no trace of the confidence model', () => {
      // The rule that showed the operator's value for two polls and then
      // silently swapped to the device's. Its symbols are distinctive enough
      // to sweep as bare identifiers — unlike the state words themselves,
      // nothing else in the web source is called either of these.
      const found = offenders(
        /\b(deriveConfidence|deriveDisplayValue)\b/,
        THE_GATE
      )
      expect(
        found,
        'the confidence model is back:\n  ' + found.join('\n  ')
      ).toEqual([])
    })

    it('leaves no trace of the counter the confidence model read', () => {
      // `pollsSinceSent` was published on every judged block and nothing ever
      // incremented it — a permanent zero the frontend nonetheless branched
      // on. It is swept rather than merely deleted because the generated
      // client would hand it straight back if it reappeared on the wire, and a
      // re-derived "has it been long enough?" rule on the client is precisely
      // the divergence the server-side judgment exists to prevent. If the
      // gateway needs to say a write is overdue, it says `stuck`.
      const found = offenders(/\b(pollsSinceSent)\b/, THE_GATE)
      expect(found, 'pollsSinceSent is back:\n  ' + found.join('\n  ')).toEqual(
        []
      )
    })
  })
}
