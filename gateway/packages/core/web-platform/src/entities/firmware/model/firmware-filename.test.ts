// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import {
  parseFirmwareFilename,
  describeFilenameError,
  imageFilenameExample,
  NEUTRAL_BUNDLE_EXAMPLE,
  NEUTRAL_IMAGE_EXAMPLE,
} from './firmware-filename'
import type { ServedTargets } from './firmware-processor'

const TARGETS: ServedTargets = [
  { id: 'mainchip', label: 'Main chip', description: '', kind: 'image', applyOrder: 0 },
  { id: 'app', label: 'Application', description: '', kind: 'bundle', applyOrder: 1 },
]

describe('parseFirmwareFilename', () => {
  it('parses main-v1_2.gbl', () => {
    expect(parseFirmwareFilename('main-v1_2.gbl')).toEqual({
      processor: 'main',
      version: '1.2',
    })
  })

  it('parses coproc-v10_0.gbl with multi-digit major', () => {
    expect(parseFirmwareFilename('coproc-v10_0.gbl')).toEqual({
      processor: 'coproc',
      version: '10.0',
    })
  })

  it('rejects uppercase processor', () => {
    expect(parseFirmwareFilename('MAINCHIP-v1_2.gbl')).toBeNull()
  })

  it('rejects missing dash separator', () => {
    expect(parseFirmwareFilename('main_v1_2.gbl')).toBeNull()
  })

  it('rejects dotted version', () => {
    expect(parseFirmwareFilename('main-v1.2.gbl')).toBeNull()
  })

  it('rejects missing minor segment', () => {
    expect(parseFirmwareFilename('main-v1.gbl')).toBeNull()
  })

  it('rejects non-gbl extension', () => {
    expect(parseFirmwareFilename('main-v1_2.hex')).toBeNull()
  })

  it('rejects empty string', () => {
    expect(parseFirmwareFilename('')).toBeNull()
  })

  it("parses a pack's .bin image as its kind", () => {
    expect(parseFirmwareFilename('board-v1_4.bin')).toEqual({
      processor: 'board',
      version: '1.4',
    })
    expect(parseFirmwareFilename('board.bin')).toBeNull()
    expect(parseFirmwareFilename('Board-v1_4.bin')).toBeNull()
    expect(parseFirmwareFilename('app-v1_4.bin')).toBeNull()
  })

  it('refuses a .bin naming a served image target, which takes a .gbl', () => {
    expect(parseFirmwareFilename('mainchip-v1_4.bin', TARGETS)).toBeNull()
    expect(parseFirmwareFilename('board-v1_4.bin', TARGETS)).not.toBeNull()
  })

  it('parses an application bundle as processor app, version <app>@<version>', () => {
    expect(parseFirmwareFilename('envsensor-0.3.0.fpk')).toEqual({
      processor: 'app',
      version: 'envsensor@0.3.0',
    })
  })

  it('splits a bundle at the first dash, so the version may carry dashes', () => {
    expect(parseFirmwareFilename('my_app-1.0.0-rc1.fpk')).toEqual({
      processor: 'app',
      version: 'my_app@1.0.0-rc1',
    })
  })

  it('rejects a bundle whose app name has uppercase letters', () => {
    expect(parseFirmwareFilename('EnvSensor-0.3.0.fpk')).toBeNull()
  })

  it('rejects a bundle with no version', () => {
    expect(parseFirmwareFilename('envsensor.fpk')).toBeNull()
    expect(parseFirmwareFilename('envsensor-.fpk')).toBeNull()
  })

  it('rejects a bundle app name longer than 23 characters', () => {
    expect(parseFirmwareFilename(`${'a'.repeat(24)}-1.0.fpk`)).toBeNull()
    expect(parseFirmwareFilename(`${'a'.repeat(23)}-1.0.fpk`)).not.toBeNull()
  })

  it('rejects a bundle version longer than 15 characters', () => {
    expect(parseFirmwareFilename(`app-${'1'.repeat(16)}.fpk`)).toBeNull()
    expect(parseFirmwareFilename(`app-${'1'.repeat(15)}.fpk`)).not.toBeNull()
  })
})

describe('describeFilenameError', () => {
  it('flags non-gbl extensions distinctly', () => {
    expect(describeFilenameError('foo.zip')).toContain('zip')
    expect(describeFilenameError('foo.zip')).toContain('.gbl')
    expect(describeFilenameError('foo.zip')).toContain('.fpk')
  })

  it('gives the bundle name format for a misnamed .fpk', () => {
    expect(describeFilenameError('EnvSensor.fpk')).toContain(
      '<app>-<version>.fpk'
    )
    expect(describeFilenameError('EnvSensor.fpk')).toContain('"EnvSensor.fpk"')
  })

  it('gives a neutral example bundle name unless the product supplies one', () => {
    expect(describeFilenameError('Bad.fpk')).toContain(NEUTRAL_BUNDLE_EXAMPLE)
    expect(describeFilenameError('Bad.fpk')).not.toContain('envsensor')
    expect(describeFilenameError('Bad.fpk', 'thing-2.0.fpk')).toContain(
      'e.g. thing-2.0.fpk'
    )
  })

  it('gives the library name format for a misnamed .bin', () => {
    expect(describeFilenameError('board.bin')).toContain('<kind>-v<major>_<minor>.bin')
    expect(describeFilenameError('board.bin')).toContain('"board.bin"')
  })

  it('reports missing extension', () => {
    expect(describeFilenameError('foo')).toContain('no extension')
  })

  it('falls back to format hint for valid extension but bad shape', () => {
    expect(describeFilenameError('foo.gbl')).toContain(NEUTRAL_IMAGE_EXAMPLE)
    expect(describeFilenameError('foo.gbl')).toContain('"foo.gbl"')
  })

  it("names the first served chip's image as the example", () => {
    expect(imageFilenameExample(TARGETS)).toBe('mainchip-v1_0.gbl')
    expect(imageFilenameExample([])).toBe(NEUTRAL_IMAGE_EXAMPLE)
    expect(
      describeFilenameError('foo.gbl', NEUTRAL_BUNDLE_EXAMPLE, imageFilenameExample(TARGETS))
    ).toContain('e.g. mainchip-v1_0.gbl')
  })
})
