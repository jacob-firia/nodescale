#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Post-process step for `pnpm generate:api`.
 *
 * Rewrites the two generated files so every OpenAPI field with
 * `format: date-time` becomes a Timestamp instance at runtime AND is
 * typed as Timestamp at compile time.
 *
 *   zod.gen.ts: z.string().datetime() → z.string().datetime().transform(s => new Timestamp(s))
 *   types.gen.ts: field: string (or string | null) → field: Timestamp (or Timestamp | null)
 *
 * The field list for types.gen.ts comes from a checked-in OpenAPI snapshot.
 * It defaults to the reference application's snapshot
 * (gateway-server/tests/snapshots/demo.openapi.json, the same source this
 * package's openapi-ts.config.ts feeds); pass `--spec <path>` (or set
 * WRAP_TIMESTAMPS_SPEC) to point at another product's snapshot so each
 * package that generates its own client wraps against its own spec. The
 * zod.gen.ts transform uses regex because `.datetime()` is unambiguous — any
 * occurrence is always a date-time validator.
 *
 * Every input is a flag with a default for this package's own client, so this
 * script serves any package that generates a client from a gateway-server
 * snapshot:
 *
 *   --spec <path>                 snapshot to read date-time fields from
 *   --out <dir>                   generated directory to rewrite in place
 *   --timestamp-import <specifier> module the injected `Timestamp` comes from
 *
 * Each also has a WRAP_TIMESTAMPS_{SPEC,OUT,IMPORT} env equivalent.
 */

import { readFileSync, realpathSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = fileURLToPath(new URL('.', import.meta.url))
const DEFAULT_OUT_DIR = resolve(HERE, '../src/shared/api/generated')
const DEFAULT_SPEC_PATH = resolve(
  HERE,
  '../../../../gateway-server/tests/snapshots/demo.openapi.json'
)
const TIMESTAMP_IMPORT =
  "import { Timestamp } from '@iot/ui/shared/lib/timestamp'\n"

/**
 * Read a `--flag <value>` argv pair, falling back to an env var then a default.
 * Relative paths resolve against the current working directory; absolute paths
 * are used as-is. Callers that want a raw (non-path) value pass `asPath: false`.
 */
function readOption(flag, envVar, fallback, { asPath = true } = {}) {
  const idx = process.argv.indexOf(flag)
  const raw =
    idx !== -1 && process.argv[idx + 1]
      ? process.argv[idx + 1]
      : process.env[envVar]
  if (!raw) return fallback
  return asPath ? resolve(process.cwd(), raw) : raw
}

/**
 * Which product's OpenAPI snapshot supplies the date-time field list.
 * `--spec <path>` → WRAP_TIMESTAMPS_SPEC → the reference application's snapshot.
 */
const resolveSpecPath = () =>
  readOption('--spec', 'WRAP_TIMESTAMPS_SPEC', DEFAULT_SPEC_PATH)

/**
 * Which generated directory to rewrite in place.
 * `--out <dir>` → WRAP_TIMESTAMPS_OUT → @iot/web-platform's generated client.
 *
 * A package that serves a product's own operations generates its own client
 * from that product's snapshot, so the pair of paths this rewrites has to
 * follow the caller rather than being pinned to one package.
 */
const resolveOutDir = () =>
  readOption('--out', 'WRAP_TIMESTAMPS_OUT', DEFAULT_OUT_DIR)

/**
 * The import statement injected at the top of both rewritten files.
 * `--timestamp-import <specifier>` → WRAP_TIMESTAMPS_IMPORT →
 * `@iot/ui/shared/lib/timestamp`.
 *
 * The default names the class where it actually lives, because the default
 * output directory is @iot/web-platform's generated client, and that package
 * has no `@` alias — its own files import each other relatively, so a sigil
 * such as `@/shared/lib/timestamp` would resolve nowhere. The generated
 * directory is gitignored and rebuilt by a postinstall hook, so this default is
 * what every `pnpm install` writes.
 *
 * Every path must resolve to the same `Timestamp` class — @iot/ui's, which
 * core's `shared/lib/timestamp` re-exports — or `instanceof` checks across the
 * seam would fail.
 */
function resolveTimestampImport() {
  const specifier = readOption(
    '--timestamp-import',
    'WRAP_TIMESTAMPS_IMPORT',
    null,
    { asPath: false }
  )
  return specifier
    ? `import { Timestamp } from '${specifier}'\n`
    : TIMESTAMP_IMPORT
}

/**
 * Suffixes @hey-api/openapi-ts (0.91) synthesises from a base schema name.
 * Only 'Writable' has date-time fields in the current gateway-server snapshot.
 * 'Input' and 'Output' variants also appear but carry no date-time properties.
 *
 * The hardened verify-timestamp-transforms.mjs is the backstop: any suffix
 * variant whose Zod schema is transformed but whose TS type is still `string`
 * will fail CI. Extend this list only when a new suffixed variant with date-time
 * fields is introduced.
 */
const GENERATOR_SUFFIXES = ['Writable']

async function main() {
  const spec = readSpec(resolveSpecPath())
  const dateTimeFields = collectDateTimeFields(spec)
  const outDir = resolveOutDir()
  const timestampImport = resolveTimestampImport()
  const zodPath = resolve(outDir, 'zod.gen.ts')
  const typesPath = resolve(outDir, 'types.gen.ts')
  // Read both files + compute rewrites in memory BEFORE writing either. If any
  // step throws (e.g. types.gen.ts missing), neither file is touched, so the
  // two generated files cannot drift out of sync.
  const zodSrc = readFileSync(zodPath, 'utf-8')
  const typesSrc = readFileSync(typesPath, 'utf-8')
  const newZod = transformZod(zodSrc, timestampImport)
  const newTypes = transformTypes(typesSrc, dateTimeFields, timestampImport)
  writeFileSync(zodPath, newZod)
  writeFileSync(typesPath, newTypes)
  console.log(
    `[wrap-timestamps] rewrote ${dateTimeFields.size} fields as Timestamp`
  )
}

function readSpec(specPath) {
  try {
    return JSON.parse(readFileSync(specPath, 'utf-8'))
  } catch (err) {
    if (err?.code === 'ENOENT') {
      throw new Error(
        `OpenAPI snapshot not found at ${specPath}.\n` +
          `Regenerate it by running the gateway-server snapshot test.`
      )
    }
    throw err
  }
}

/**
 * Normalize a schema name to match openapi-ts's TypeScript identifier output.
 *
 * openapi-ts converts consecutive uppercase acronyms to Title case to produce
 * idiomatic PascalCase. Examples:
 *   SensorKPIResponse → SensorKpiResponse
 *   APIKeyMetadata → ApiKeyMetadata
 *   HTTPError → HttpError
 *
 * The algorithm:
 *   1. Insert `_` between a capital and a subsequent TitleCase token.
 *   2. Insert `_` between a lowercase and a following capital.
 *   3. Split on `_`, Title-case each segment, rejoin.
 */
function normalizeSchemaName(name) {
  return name
    .replace(/([A-Z])([A-Z][a-z])/g, '$1_$2')
    .replace(/([a-z])([A-Z])/g, '$1_$2')
    .split('_')
    .map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join('')
}

/**
 * Walk schemas under components.schemas and record every (TypeName, fieldName)
 * pair where the property has format: date-time (directly or inside a nullable
 * union). Returns a Set<string> of "TypeName.fieldName". TypeName is normalized
 * to the openapi-ts TypeScript identifier.
 */
function collectDateTimeFields(spec) {
  const out = new Set()
  const schemas = spec?.components?.schemas ?? {}
  for (const [typeName, schema] of Object.entries(schemas)) {
    visitSchema(schema, normalizeSchemaName(typeName), out)
  }
  return out
}

function visitSchema(schema, typeName, out) {
  // NOTE: Only walks top-level properties. Nested inline objects, array items,
  // and `allOf` composites are not visited — these patterns don't currently
  // appear in the gateway-server OpenAPI spec. Generator-suffixed variants
  // (`*Writable` and any others in GENERATOR_SUFFIXES) are covered by suffix
  // expansion below. Nested / array / composite `date-time` shapes remain
  // uncovered-by-design but are caught by the hardened verify script — a
  // failing CI check is the intended tripwire for patterns that don't exist yet.
  if (!schema || typeof schema !== 'object') return
  const properties = schema.properties ?? {}
  for (const [fieldName, prop] of Object.entries(properties)) {
    if (isDateTimeField(prop)) {
      out.add(`${typeName}.${fieldName}`)
      // @hey-api/openapi-ts synthesises suffixed variants (e.g. *Writable) for
      // request-body contexts. Expand to all known suffixes so the TS rewrite
      // reaches those generated types.
      for (const suffix of GENERATOR_SUFFIXES) {
        out.add(`${typeName}${suffix}.${fieldName}`)
      }
    }
  }
}

function isDateTimeField(prop) {
  if (!prop || typeof prop !== 'object') return false
  if (prop.type === 'string' && prop.format === 'date-time') return true
  const variants = prop.anyOf ?? prop.oneOf ?? []
  return variants.some(
    v => v && v.type === 'string' && v.format === 'date-time'
  )
}

function transformZod(src, timestampImport = TIMESTAMP_IMPORT) {
  if (!src.includes(timestampImport)) {
    const afterHeader = src.indexOf('\n', src.indexOf('import { z }'))
    src =
      src.slice(0, afterHeader + 1) +
      timestampImport +
      src.slice(afterHeader + 1)
  }
  src = src.replace(
    /z\.string\(\)\.datetime\(\)(?!\.transform)/g,
    'z.string().datetime().transform(s => new Timestamp(s))'
  )
  return src
}

function transformTypes(
  src,
  dateTimeFields,
  timestampImport = TIMESTAMP_IMPORT
) {
  if (!src.includes(timestampImport)) {
    src = timestampImport + '\n' + src
  }
  // Walk the file by type blocks, rewriting fields that are in dateTimeFields.
  // Matches `export type <Name> = {` blocks and rewrites `field: string;` or
  // `field: string | null;` inside when (typeName, field) is in the set.
  //
  // Matches @hey-api/openapi-ts 0.91 output shape: 4-space indented bodies with
  // `};` closing at column 0. The `\n};` anchor disambiguates the outer type's
  // closing from nested inline objects (whose closings are indented `\n    };`).
  // If openapi-ts changes its emission format in a future version, the walker
  // may silently no-op on affected types; `pnpm typecheck` will surface the
  // regression immediately.
  src = src.replace(
    /export type (\w+) = \{([\s\S]*?)\n\};/g,
    (_match, typeName, body) => {
      const newBody = body.replace(
        /(\n\s+)(\w+)(\??):\s*string(\s*\|\s*null)?(\s*;)/g,
        (inner, indent, fieldName, optional, nullable, semi) => {
          if (!dateTimeFields.has(`${typeName}.${fieldName}`)) return inner
          const nullablePart = nullable ? ' | null' : ''
          return `${indent}${fieldName}${optional}: Timestamp${nullablePart}${semi}`
        }
      )
      return `export type ${typeName} = {${newBody}\n};`
    }
  )
  return src
}

// Guard: only invoke main() when executed directly as a script, not when the
// module is imported in tests. Comparing fileURLToPath(import.meta.url) to
// process.argv[1] is the standard ESM equivalent of CommonJS `require.main`.
// Both sides are real paths: run as another package's `wrap-timestamps` bin,
// argv[1] names the file through that package's node_modules symlink, while
// import.meta.url is already resolved.
if (
  process.argv[1] &&
  realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)
) {
  main().catch(err => {
    console.error('[wrap-timestamps] failed:', err)
    process.exit(1)
  })
}

// Named exports for regression tests. The I/O helpers (readSpec, main) are
// intentionally NOT exported — tests feed synthetic fixtures directly.
export {
  GENERATOR_SUFFIXES,
  normalizeSchemaName,
  collectDateTimeFields,
  visitSchema,
  isDateTimeField,
  transformZod,
  transformTypes,
}
