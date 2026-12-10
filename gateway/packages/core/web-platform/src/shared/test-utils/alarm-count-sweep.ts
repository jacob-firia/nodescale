// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * "How many alarms need attention" is answered by the gateway, once.
 *
 * The number reached twelve independently-coded tallies across the web apps
 * and the server, computed four different ways, and an operator could read
 * ALARM / 2 on a device's roster row and NORMAL on that same device's
 * overview card in the same second. None of those tallies was written
 * carelessly — each one was locally reasonable, and each new surface
 * reasonably summed the fields it could see.
 *
 * So the fields are still there (a chip that says how many alarms recovered
 * needs `rtn`), but adding them together to decide what needs attention is
 * not. `annunciated` is that answer, computed once on the gateway; a surface
 * that sums its way to a second one will disagree with the first the next time
 * the rule moves.
 *
 * The rule is about surfaces, and surfaces live in every package that renders
 * an alarm count, so each such package runs this sweep over its own source.
 *
 * When it fails, the fix is to read `annunciated` — not to widen the sweep.
 * If a surface genuinely needs a sum this rule forbids, the sum belongs on the
 * server as a named field, so every surface gets the same one.
 */

import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

const COUNT_FIELDS = ['activeUnacknowledged', 'activeAcknowledged', 'rtn']

/**
 * An alarm-count field on either side of a `+`.
 *
 * Deliberately narrow: it looks for addition, not for the fields themselves.
 * Reading `counts.rtn` to label a chip is correct and must stay lintable-free;
 * adding it to `counts.activeUnacknowledged` is the defect. (Written out as a
 * sum, that example would match this sweep, which reads this file too.)
 */
const SUMMED = new RegExp(
  `(?:\\.(?:${COUNT_FIELDS.join('|')})\\s*\\)?\\s*\\+)` +
    `|(?:\\+\\s*\\(?[\\w?.]*\\.(?:${COUNT_FIELDS.join('|')})\\b)`,
  'g'
)

function sourceFiles(dir: string, acc: string[] = []): string[] {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) {
      if (entry.name === 'generated' || entry.name === 'node_modules') continue
      sourceFiles(full, acc)
      continue
    }
    if (!/\.tsx?$/.test(entry.name)) continue
    // Tests may write the forbidden formula out to assert against it.
    if (/\.(test|stories|fixtures)\.tsx?$/.test(entry.name)) continue
    acc.push(full)
  }
  return acc
}

/** The sweep over one package's source; `root` is the package's `src/`. */
export function describeAlarmCountSweep(root: string): void {
  describe('alarm counts are not re-summed in the frontend', () => {
    it('can still see the source it claims to sweep', () => {
      // A sweep that has lost its subject reports exactly what a clean one
      // does, so the reach is asserted rather than assumed: a root that still
      // resolves but holds no source fails here.
      expect(existsSync(root), `${root} does not exist`).toBe(true)
      expect(
        sourceFiles(root).length,
        `${root} holds no source`
      ).toBeGreaterThan(0)
    })

    it('finds no surface adding alarm-count fields together', () => {
      const offenders: string[] = []
      for (const file of sourceFiles(root)) {
        const source = readFileSync(file, 'utf8')
        for (const match of source.matchAll(SUMMED)) {
          const line = source.slice(0, match.index).split('\n').length
          offenders.push(`${file.slice(root.length + 1)}:${line}  ${match[0]}`)
        }
      }
      expect(offenders).toEqual([])
    })
  })
}
