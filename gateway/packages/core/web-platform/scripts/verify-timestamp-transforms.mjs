#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * CI check: verifies that the Timestamp codegen post-process ran correctly.
 *
 *   1. Every `.datetime()` in zod.gen.ts has an adjacent `.transform(`.
 *   2. The Timestamp import exists in both generated files.
 *   3. Cross-file consistency: every field Zod transforms to Timestamp is
 *      typed `Timestamp` (or `Timestamp | null`) in types.gen.ts. A `string`
 *      annotation where Zod produces a Timestamp is a hard failure — this
 *      catches the `*Writable` class of mismatch and any future gap.
 *
 * Run it with `pnpm verify:timestamps`. Takes milliseconds.
 */

import { readFileSync } from 'node:fs'
import { resolve, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')

const DEFAULT_OUT = resolve(root, 'src/shared/api/generated')
const DEFAULT_IMPORT =
  "import { Timestamp } from '@iot/ui/shared/lib/timestamp'"

/**
 * Which generated client to verify, and which Timestamp import to expect in it.
 * Flags mirror wrap-timestamps.mjs so a package passes the same pair to both:
 *
 *   --out <dir>                    default: this package's generated client
 *   --timestamp-import <specifier>  default: @iot/ui's Timestamp, as
 *                                   wrap-timestamps.mjs writes it
 *
 * Without these, only this package's client would have a backstop, and the
 * `*Writable` suffix list in wrap-timestamps.mjs names this script as the
 * tripwire for the coverage gaps it deliberately leaves.
 */
function readOption(flag, envVar, fallback) {
  const idx = process.argv.indexOf(flag)
  return idx !== -1 && process.argv[idx + 1]
    ? process.argv[idx + 1]
    : (process.env[envVar] ?? fallback)
}

const OUT_DIR = resolve(
  process.cwd(),
  readOption('--out', 'WRAP_TIMESTAMPS_OUT', DEFAULT_OUT)
)
const ZOD = resolve(OUT_DIR, 'zod.gen.ts')
const TYPES = resolve(OUT_DIR, 'types.gen.ts')
const IMPORT = (() => {
  const specifier = readOption('--timestamp-import', 'WRAP_TIMESTAMPS_IMPORT', null)
  return specifier
    ? `import { Timestamp } from '${specifier}'`
    : DEFAULT_IMPORT
})()

// ---------------------------------------------------------------------------
// Helpers (exported for unit tests)
// ---------------------------------------------------------------------------

/**
 * Parse zod.gen.ts and return a Map<typeName, Set<fieldName>> for every field
 * that carries `.datetime().transform(s => new Timestamp(s))`.
 *
 * Handles the two patterns emitted by openapi-ts + wrap-timestamps.mjs:
 *   Direct:   `fieldName: z.string().datetime().transform(s => new Timestamp(s))`
 *   Nullable: `fieldName: z.union([\n        z.string().datetime().transform(...)`
 *
 * Fails with a non-zero exit if zero schema blocks are parsed — a verify script
 * that finds nothing and exits 0 is worse than no verify script at all.
 *
 * @param {string} zodSrc  Full text of zod.gen.ts
 * @returns {Map<string, Set<string>>}
 */
export function collectZodTransformedFields(zodSrc) {
  /** @type {Map<string, Set<string>>} */
  const result = new Map()

  // Match schema blocks: export const z<Name> = z.object({ ... \n});
  // The closing `});` is at column 0, matching openapi-ts 0.91 output.
  const blockRe = /export const (z\w+) = z\.object\(\{([\s\S]*?)\n\}\)/g
  let blockCount = 0
  let match

  while ((match = blockRe.exec(zodSrc)) !== null) {
    blockCount++
    const varName = match[1] // e.g. "zSensorViewModelWritable"
    const body = match[2]
    // Convert schema var name to TS type name by stripping the leading "z".
    // "zSensorViewModelWritable" → "SensorViewModelWritable"
    const typeName = varName.slice(1)

    /** @type {Set<string>} */
    const fieldSet = new Set()

    // Pattern 1 — direct: fieldName: z.string().datetime().transform(...)
    const directRe =
      /^\s+(\w+): z\.string\(\)\.datetime\(\)\.transform\(s => new Timestamp\(s\)\)/gm
    let fm
    while ((fm = directRe.exec(body)) !== null) fieldSet.add(fm[1])

    // Pattern 2 — nullable union:
    //   fieldName: z.union([
    //       z.string().datetime().transform(s => new Timestamp(s)),
    //       z.null()
    //   ]),
    const unionRe =
      /^\s+(\w+): z\.union\(\[\s*\n\s+z\.string\(\)\.datetime\(\)\.transform\(s => new Timestamp\(s\)\)/gm
    while ((fm = unionRe.exec(body)) !== null) fieldSet.add(fm[1])

    if (fieldSet.size > 0) result.set(typeName, fieldSet)
  }

  if (blockCount === 0) {
    console.error(
      '[verify-timestamp-transforms] FAIL: parsed zero schema blocks from ' +
        'zod.gen.ts — the file format may have changed. Re-run ' +
        '`pnpm generate:api` or check the openapi-ts version.'
    )
    process.exit(1)
  }

  return result
}

/**
 * Parse types.gen.ts and return a Map<typeName, Map<fieldName, typeAnnotation>>
 * for every field in every `export type <Name> = { ... }` block.
 *
 * Fails with a non-zero exit if zero type blocks are parsed.
 *
 * @param {string} typesSrc  Full text of types.gen.ts
 * @returns {Map<string, Map<string, string>>}
 */
export function collectTsFieldTypes(typesSrc) {
  /** @type {Map<string, Map<string, string>>} */
  const result = new Map()

  // Match type blocks: export type <Name> = { body \n};
  // The `\n};` anchor (closing at column 0) matches openapi-ts 0.91 output.
  const blockRe = /export type (\w+) = \{([\s\S]*?)\n\};/g
  let blockCount = 0
  let match

  while ((match = blockRe.exec(typesSrc)) !== null) {
    blockCount++
    const typeName = match[1]
    const body = match[2]

    /** @type {Map<string, string>} */
    const fieldMap = new Map()

    // Match field annotations: fieldName?: type;  or  fieldName: type;
    // The type ends at `;` and may contain spaces and `|`.
    const fieldRe = /^\s+(\w+)\??:\s*(.+?);$/gm
    let fm
    while ((fm = fieldRe.exec(body)) !== null) {
      fieldMap.set(fm[1], fm[2].trim())
    }

    if (fieldMap.size > 0) result.set(typeName, fieldMap)
  }

  if (blockCount === 0) {
    console.error(
      '[verify-timestamp-transforms] FAIL: parsed zero type blocks from ' +
        'types.gen.ts — the file format may have changed. Re-run ' +
        '`pnpm generate:api` or check the openapi-ts version.'
    )
    process.exit(1)
  }

  return result
}

/**
 * Cross-check: every `(typeName, fieldName)` that Zod transforms to Timestamp
 * must be annotated `Timestamp` or `Timestamp | null` in types.gen.ts.
 *
 * Returns an array of human-readable error strings. Empty array means clean.
 *
 * @param {Map<string, Set<string>>} zodFields
 * @param {Map<string, Map<string, string>>} tsFields
 * @returns {string[]}
 */
export function crossCheckZodVsTypes(zodFields, tsFields) {
  /** @type {string[]} */
  const mismatches = []

  for (const [typeName, fieldSet] of zodFields) {
    const tsTypeMap = tsFields.get(typeName)
    for (const fieldName of fieldSet) {
      const ann = tsTypeMap?.get(fieldName)
      if (ann !== 'Timestamp' && ann !== 'Timestamp | null') {
        mismatches.push(
          `${typeName}.${fieldName}: Zod wraps to Timestamp but TS type is ` +
            `\`${ann ?? '(field not found)'}\``
        )
      }
    }
  }

  return mismatches
}

// ---------------------------------------------------------------------------
// Main execution (only when run as a script, not when imported in tests)
// ---------------------------------------------------------------------------

function run() {
  const errors = []

  const zod = readFileSync(ZOD, 'utf-8')
  const types = readFileSync(TYPES, 'utf-8')

  // Check 1: Timestamp import present in both files.
  if (!zod.includes(IMPORT)) errors.push(`${ZOD} is missing Timestamp import`)
  if (!types.includes(IMPORT)) errors.push(`${TYPES} is missing Timestamp import`)

  // Check 2: Every .datetime() in zod.gen.ts is wrapped with .transform().
  const datetimeCount = (zod.match(/\.datetime\(\)/g) ?? []).length
  const transformCount = (
    zod.match(/\.datetime\(\)\.transform\(s => new Timestamp\(s\)\)/g) ?? []
  ).length
  if (datetimeCount !== transformCount) {
    errors.push(
      `zod.gen.ts has ${datetimeCount} .datetime() calls but only ` +
        `${transformCount} are wrapped in .transform(). Did pnpm generate:api ` +
        `run without the wrap-timestamps.mjs post-process?`
    )
  }

  // Check 3: Cross-file consistency — every Zod-transformed field must be
  // Timestamp-typed in types.gen.ts (catches *Writable mismatches and any
  // future nested-coverage gap).
  const zodFields = collectZodTransformedFields(zod)
  const tsFields = collectTsFieldTypes(types)
  const mismatches = crossCheckZodVsTypes(zodFields, tsFields)
  if (mismatches.length > 0) {
    errors.push(
      `${mismatches.length} field(s) are Timestamp in Zod but \`string\` (or ` +
        `absent) in types.gen.ts — did the \`*Writable\` suffix expansion run ` +
        `in wrap-timestamps.mjs?\n` +
        mismatches.map(m => `    ${m}`).join('\n')
    )
  }

  if (errors.length > 0) {
    console.error('[verify-timestamp-transforms] FAIL:')
    for (const e of errors) console.error(`  - ${e}`)
    process.exit(1)
  }

  console.log(
    `[verify-timestamp-transforms] OK — ${datetimeCount} wrapped datetime ` +
      `fields, cross-file consistency clean`
  )
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  run()
}
