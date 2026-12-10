// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  countTagScanning,
  joinCountParts,
  outOfServiceNote,
} from './fleet-counts'

describe('outOfServiceNote', () => {
  it('names the rows a count left out', () => {
    expect(outOfServiceNote(3)).toBe('+3 out of service')
  })

  it('says nothing when nothing was left out', () => {
    expect(outOfServiceNote(0)).toBeNull()
    expect(outOfServiceNote(undefined)).toBeNull()
    expect(outOfServiceNote(null)).toBeNull()
  })
})

describe('joinCountParts', () => {
  it('drops the parts that are absent', () => {
    expect(joinCountParts('1 online', '4 offline', outOfServiceNote(0))).toBe(
      '1 online · 4 offline'
    )
    expect(joinCountParts('1 online', '4 offline', outOfServiceNote(3))).toBe(
      '1 online · 4 offline · +3 out of service'
    )
  })
})

describe('countTagScanning', () => {
  it('counts tag-capable devices only, scanning or not', () => {
    // The Tags page must divide by the tag-capable devices (8), as Fleet
    // Commands does, not by every device in the list (14).
    const devices = [
      { isTagNode: true, tagScanEnabled: true },
      { isTagNode: true, tagScanEnabled: false },
      { isTagNode: true, tagScanEnabled: null },
      { isTagNode: false, tagScanEnabled: null },
      {},
    ]
    expect(countTagScanning(devices)).toEqual({ capable: 3, scanning: 1 })
  })
})
