// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { NODE_SET } from './node-set'

const CORE_ROOT = join(import.meta.dirname, '../../../../../../..')

describe('NODE_SET', () => {
  it("is the data model's name for the base set", () => {
    const fragment = readFileSync(join(CORE_ROOT, 'shared/features_core.py'), 'utf8')
    const defined = /^NODE_SET = "([^"]+)"$/m.exec(fragment)
    expect(defined?.[1]).toBe(NODE_SET)
  })
})
