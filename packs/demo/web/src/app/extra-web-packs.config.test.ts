// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { mkdtempSync, writeFileSync } from 'fs'
import { tmpdir } from 'os'
import path from 'path'
import { describe, expect, it } from 'vitest'

import {
  EXTRA_WEB_PACKS_ENV,
  NO_EXTRA_PACKS,
  extraWebPacksModule,
} from '../../extra-web-packs.config'
import { extraWebPacks } from './extra-web-packs'

describe('extraWebPacksModule', () => {
  it('is the app’s own module, which adds no pack, when the variable is unset or empty', () => {
    expect(extraWebPacksModule({})).toBe(NO_EXTRA_PACKS)
    expect(extraWebPacksModule({ [EXTRA_WEB_PACKS_ENV]: '' })).toBe(
      NO_EXTRA_PACKS
    )
    expect(
      extraWebPacks({ apiBase: () => '/api', useRole: () => null })
    ).toEqual([])
  })

  it('is the module the variable names', () => {
    const named = path.join(
      mkdtempSync(path.join(tmpdir(), 'extra-')),
      'packs.ts'
    )
    writeFileSync(named, 'export function extraWebPacks() { return [] }\n')
    expect(extraWebPacksModule({ [EXTRA_WEB_PACKS_ENV]: named })).toBe(named)
  })

  it('refuses a relative path and a path with no file', () => {
    expect(() =>
      extraWebPacksModule({ [EXTRA_WEB_PACKS_ENV]: 'packs.ts' })
    ).toThrow(/absolute path/)
    expect(() =>
      extraWebPacksModule({ [EXTRA_WEB_PACKS_ENV]: '/no/such/packs.ts' })
    ).toThrow(/names no file/)
  })
})
