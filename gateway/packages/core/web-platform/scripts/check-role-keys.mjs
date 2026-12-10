#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Fails when a gateway web screen gates a control on a `METHOD /path` key the
 * generated route-role table does not have. An unknown key reads as owner-only
 * (roles.ts `minimumRole`), so a typo hides a control from operators without
 * any error; this check turns that into a failure.
 *
 * Scans the non-test sources of each web package root for string literals
 * shaped like `'POST /api/...'`.
 *
 *   node scripts/check-role-keys.mjs                 this package and the reference console
 *   node scripts/check-role-keys.mjs --root <dir>    a product's web package too; repeatable
 *   node scripts/check-role-keys.mjs --table <file>  a product's own generated table too; repeatable
 */
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const gateway = resolve(here, '../../../..')

const SKIP = /(\.test\.|\.spec\.|test-helpers|\.gen\.ts$|\/generated\/)/
const KEY = /'((?:GET|POST|PUT|PATCH|DELETE) \/api\/[^']+)'/g

function parseArgs(argv) {
  const options = {
    tables: [resolve(here, '../src/shared/api/generated/route-roles.gen.ts')],
    roots: [
      resolve(here, '../src'),
      resolve(gateway, '../packs/demo/web/src'),
    ],
  }
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i]
    if (arg === '--root') options.roots.push(resolve(argv[++i]))
    else if (arg === '--table') options.tables.push(resolve(argv[++i]))
    else throw new Error(`unknown argument ${arg}`)
  }
  return options
}

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) yield* files(path)
    else if (/\.tsx?$/.test(name) && !SKIP.test(path)) yield path
  }
}

const options = parseArgs(process.argv.slice(2))
// The package's table and every product table registered over it (registerRouteRoles).
const known = new Set(
  options.tables.flatMap(file =>
    [...readFileSync(file, 'utf8').matchAll(/^ {2}'([A-Z]+ \/[^']+)':/gm)].map(m => m[1])
  )
)

const missing = []
let used = 0
for (const root of options.roots) {
  if (!existsSync(root)) continue
  for (const file of files(root)) {
    const text = readFileSync(file, 'utf8')
    for (const m of text.matchAll(KEY)) {
      used += 1
      if (!known.has(m[1])) missing.push(`${relative(process.cwd(), file)}: ${m[1]}`)
    }
  }
}

if (missing.length > 0) {
  console.error(`check-role-keys: ${missing.length} key(s) not in route-roles.gen.ts:`)
  for (const line of missing) console.error(`  ${line}`)
  process.exit(1)
}
console.log(`check-role-keys: all ${used} role keys are in the table (${known.size} routes)`)
