// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The alarm table is framework code: what it says about a device kind comes
 * from the kind's registration (`listFilters`), never from a kind named here.
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const source = readFileSync(
  fileURLToPath(new URL('./alarm-table-alarms-table.tsx', import.meta.url)),
  'utf8'
)

describe('the alarm table', () => {
  it('compares its device kind with no literal', () => {
    expect(source).not.toMatch(/deviceType\s*[!=]==?\s*['"`]/)
    expect(source).not.toMatch(/['"`]\s*[!=]==?\s*deviceType/)
  })

  it('takes a scoped description from the kind registry', () => {
    expect(source).toMatch(/listFilters\.alarmsDescription/)
  })
})
