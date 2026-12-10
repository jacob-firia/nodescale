// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Settings tab names no feature set and no property: what it shows comes
 * from the node's checklist and its schema's hints, so a new application's
 * settings appear with no console change.
 *
 * The check reads the tab's source and fails on any string literal that is a
 * feature-set or property name of the data model: every name in the
 * allocation locks' property inventories (the core's and each pack's here).
 */
import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { NODE_SET } from '../../../shared/config'

const HERE = import.meta.dirname
const CORE_ROOT = join(HERE, '../../../../../../../..')
const LOCKS = [
  join(CORE_ROOT, 'shared/feature_allocation.lock.yaml'),
  ...readdirSync(join(CORE_ROOT, 'packs')).map(pack =>
    join(CORE_ROOT, 'packs', pack, 'feature_allocation.lock.yaml')
  ),
]

/** Set names (two-space keys) and property names (four-space keys) of each inventory. */
export function dataModelNames(lockText: string): Set<string> {
  const names = new Set<string>()
  const inventory = lockText.split('property_inventory:')[1]?.split('# --- END GENERATED')[0] ?? ''
  for (const m of inventory.matchAll(/^ {2,4}([A-Za-z_][A-Za-z0-9_]*):/gm)) names.add(m[1]!)
  return names
}

function allNames(): Set<string> {
  const names = new Set<string>()
  for (const lock of LOCKS) {
    let text: string
    try {
      text = readFileSync(lock, 'utf8')
    } catch {
      continue // a pack without a lock of its own
    }
    for (const name of dataModelNames(text)) names.add(name)
  }
  return names
}

function sources(): { file: string; text: string }[] {
  return readdirSync(HERE)
    .filter(f => /\.(ts|tsx)$/.test(f) && !/\.test\.(ts|tsx)$/.test(f))
    .map(file => ({ file, text: readFileSync(join(HERE, file), 'utf8') }))
}

function literals(text: string): string[] {
  return [...text.matchAll(/'([^'\n]*)'|"([^"\n]*)"/g)].map(m => m[1] ?? m[2] ?? '')
}

describe('the Settings tab names no data model', () => {
  it('reads the inventories', () => {
    const names = allNames()
    expect(names.has('sample_interval')).toBe(true)
    expect(names.has(NODE_SET)).toBe(true)
  })

  it('has no feature-set or property literal', () => {
    const forbidden = allNames()
    const found = sources().flatMap(({ file, text }) =>
      literals(text)
        .filter(lit => forbidden.has(lit))
        .map(lit => `${file}: '${lit}'`)
    )
    expect(found).toEqual([])
  })
})
