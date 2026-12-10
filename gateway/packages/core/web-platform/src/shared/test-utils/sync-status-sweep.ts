// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The display invariant, as a gate.
 *
 * The collapse's promise to operators is universal: anywhere a writable value
 * is rendered, `desired != reported` is visible. Controls show intent plus a
 * pending marker; status surfaces show reported reality. That is a claim about
 * *every* surface, and a claim about every surface decays the moment someone
 * adds a new one — so it is swept rather than asserted.
 *
 * What is swept is the bypass, not the mention. A file that reads the pair and
 * consults the shared derivation is doing the intended thing: a control shows
 * the target it is holding and gets its pending state from the primitive,
 * which is exactly the grammar. A file that reads the pair and derives its own
 * answer has re-implemented the judgment the gateway exists to make, and that
 * is the failure this catches.
 *
 * Showing the pair *itself* is the third case, and it is compliant without the
 * primitive: a properties tab that puts Reported and Target side by side and
 * judges neither satisfies the promise more directly than any marker could.
 * Each package that renders twin values runs this sweep over its own source,
 * naming such files in its own exemption list with that reason.
 *
 * ## The distinction that makes it work
 *
 * Importing `sync-status.display` is **not** consulting the primitive. That
 * module is the vocabulary — labels, tones, explainers. The primitive is the
 * derivation: `sync-status.derive` and the hooks over it.
 * A twin inspector that imports the vocabulary and then hand-derives
 * divergence inline (`prop.desired !== prop.reported`) reads as compliant to
 * any check keyed on "imports something sync-shaped", and is the precise
 * shape this gate is for. Keying on the vocabulary would pass it silently.
 *
 * ## Why a whitelist rather than a cleverer pattern
 *
 * Because the words are ordinary. `reported` and `desired` mean one thing on a
 * device twin and something unrelated elsewhere — a presenter can read
 * `live?.reported`, a source's "is it reporting" boolean, and
 * no regex separates that from a property's reported value. So a file that
 * looks non-compliant is named here with its reason, in the same spirit as the
 * vocabulary gate's AUTHORITATIVE list. A heuristic pointed at words with
 * innocent uses flags many files and teaches people to ignore it.
 */

import { readFileSync, globSync, existsSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

/** Member access on a judged block — `value.reported`, `prop?.desired`. */
const READS_THE_PAIR = /\.(desired|reported)\b/

/**
 * The derivation, not the vocabulary. `sync-status.display` is deliberately
 * absent: see the header.
 *
 * Matched by symbol as well as by module path. A file that imports the hook
 * through a package barrel (`@iot/web-platform/shared/hooks`) never contains
 * the string `use-nv-sync`, so for cross-package consumers, which import
 * through barrels, a path-only pattern would read every one of them as
 * deriving its own answer. The three names are exact exports
 * with no innocent uses, which is what keeps this from becoming the kind of
 * loose word-match the header warns about.
 */
const CONSULTS_THE_PRIMITIVE =
  /sync-status\.derive|use-nv-sync|use-sync-status|\b(useNvSync|useSyncStatus|deriveSyncDisplay)\b/

/** The one exemption granted by identity rather than by a stated exception. */
export const IS_THE_PRIMITIVE = 'is the primitive'

/** A test asserting an API shape is not a render. */
function isSweepable(rel: string): boolean {
  if (rel.startsWith('shared/api/generated/')) return false
  return !/\.(test|stories|fixtures)\.(ts|tsx)$/.test(rel)
}

/**
 * The sweep over one package's source.
 *
 * `root` is the package's `src/`. `allowed` names the files there that read the
 * pair without the primitive, keyed by their path under `root`, each with the
 * reason it is exempt. A new entry is a design decision and should read like
 * one: "it is the primitive", "it renders nothing", "it is a different
 * vocabulary", or "it is out of scope and here is which rule says so".
 */
export function describeSyncStatusSweep(
  root: string,
  allowed: ReadonlyMap<string, string>
): void {
  function sourceFiles(): { rel: string; path: string }[] {
    // withFileTypes for the same reason the vocabulary gate uses it: the browser
    // tier writes screenshot baselines into directories named `*.browser.test.tsx`,
    // and reading one throws EISDIR on a test that has nothing to do with it.
    return globSync('**/*.{ts,tsx}', { cwd: root, withFileTypes: true })
      .filter(entry => entry.isFile())
      .map(entry => {
        const path = join(entry.parentPath, entry.name)
        return { rel: relative(root, path).split('\\').join('/'), path }
      })
      .filter(entry => isSweepable(entry.rel))
  }

  describe('the display invariant', () => {
    it('can still see the source it claims to sweep', () => {
      // A sweep that has lost its subject reports exactly what a clean one does,
      // so the reach is asserted, against a root that resolves but holds no
      // source.
      expect(existsSync(root), `${root} does not exist`).toBe(true)
      expect(sourceFiles().length, `${root} holds no source`).toBeGreaterThan(0)
    })

    it('renders no judged block without consulting the shared derivation', () => {
      const offenders: string[] = []

      for (const { rel, path } of sourceFiles()) {
        const text = readFileSync(path, 'utf8')
        if (!READS_THE_PAIR.test(text)) continue
        if (CONSULTS_THE_PRIMITIVE.test(text)) continue
        if (allowed.has(rel)) continue
        offenders.push(rel)
      }

      expect(
        offenders,
        'these read `desired`/`reported` but derive their own answer instead of ' +
          'the shared primitive. Either read the state from `sync-status.derive` ' +
          '(or a `sync-marker` component), or add the file to allowed with the ' +
          'reason it is exempt:\n  ' +
          offenders.join('\n  ')
      ).toEqual([])
    })

    it('keeps every exemption earning its place', () => {
      // An allowlist nobody prunes is how a gate goes quietly permissive: a file
      // that stops reading the pair, or starts using the primitive properly,
      // should lose its entry rather than sit here implying an exception nobody
      // takes.
      const stale: string[] = []

      for (const [rel, reason] of allowed) {
        let text: string
        try {
          text = readFileSync(join(root, rel), 'utf8')
        } catch {
          stale.push(`${rel}: file is gone (${reason})`)
          continue
        }
        // A file exempt because it IS the primitive cannot go stale by
        // consulting one — it contains the definition, which is the same text a
        // call site would contain. Identity is checked first so the staleness
        // rule below stays about call sites.
        if (reason === IS_THE_PRIMITIVE) continue
        if (!READS_THE_PAIR.test(text)) {
          stale.push(`${rel}: does not read the pair (${reason})`)
        } else if (CONSULTS_THE_PRIMITIVE.test(text)) {
          stale.push(
            `${rel}: now consults the primitive, so needs no exemption`
          )
        }
      }

      expect(stale, 'stale exemptions:\n  ' + stale.join('\n  ')).toEqual([])
    })
  })
}
