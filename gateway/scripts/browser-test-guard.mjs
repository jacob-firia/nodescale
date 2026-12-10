#!/usr/bin/env node
// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Guard for the Chromium-backed Vitest `browser` tier.
 *
 * The tier launches a real headless Chromium per test file, so running the
 * whole tier at once fans out across the worker pool and can exhaust RAM. This
 * guard requires either a specific file path or an explicit `--all` opt-in.
 * (The vitest project also caps `maxWorkers`, so even `--all` stays bounded.)
 *
 * Usage:
 *   node scripts/browser-test-guard.mjs [--project=<name>] <file-path>
 *   node scripts/browser-test-guard.mjs [--project=<name>] --all
 *
 * Defaults to the `browser` project, which is the only caller today.
 */

import { spawnSync } from 'node:child_process'

const args = process.argv.slice(2)

// Guard-owned `--project=<name>` (default 'browser'); stripped before forwarding
// so it isn't passed to vitest twice.
const projectArg = args.find(a => a.startsWith('--project='))
const project = projectArg ? projectArg.slice('--project='.length) : 'browser'
const forwarded = args.filter(a => a !== projectArg)

// pnpm script name + example file used only in the help text.
const scriptName = 'test:browser'
const exampleFile = 'src/path/to/file.browser.test.tsx'

function run(vitestArgs) {
  // Inherits cwd from the calling package (pnpm runs this from the package dir)
  const result = spawnSync(
    'npx',
    ['vitest', 'run', '--project', project, '--passWithNoTests', ...vitestArgs],
    { stdio: 'inherit' },
  )
  process.exit(result.status ?? 1)
}

// Allow --all to explicitly opt into running the whole tier.
if (forwarded.includes('--all')) {
  run(forwarded.filter(a => a !== '--all'))
}

// Otherwise require at least one file path argument.
const fileArgs = forwarded.filter(a => !a.startsWith('-'))
if (fileArgs.length === 0) {
  console.error(`\n  ⚠  ${project} tests require a specific file path.\n`)
  console.error('  Usage:')
  console.error(`    pnpm ${scriptName} ${exampleFile}`)
  console.error('')
  console.error(`  To run ALL ${project} tests (slow):`)
  console.error(`    pnpm ${scriptName} -- --all\n`)
  process.exit(1)
}

run(forwarded)
