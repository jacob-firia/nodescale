// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import {
  compareProcessorsForDisplay,
  formatDeviceVersion,
  formatTargetLabel,
  formatTargetsLabel,
  formatVersionLabel,
  isAppProcessor,
  isLibraryOnlyProcessor,
  parseBundleId,
  isRolloutTarget,
  processorDescription,
  processorGroupTitle,
  processorLabel,
  targetDisplayOrder,
  targetStepOrder,
  type ServedTargets,
} from './firmware-processor'

/** A made-up board's served list: one fed chip, one self-applied, then the bundles. */
const TARGETS: ServedTargets = [
  { id: 'mainchip', label: 'Main chip', description: 'The core.', kind: 'image', applyOrder: 1 },
  { id: 'radio', label: 'Radio', description: 'The radio.', kind: 'image', applyOrder: 0 },
  { id: 'app', label: 'Application', description: 'A bundle.', kind: 'bundle', applyOrder: 2 },
]

describe('parseBundleId', () => {
  it('splits <app>@<version>', () => {
    expect(parseBundleId('envsensor@0.3.0')).toEqual({
      app: 'envsensor',
      version: '0.3.0',
    })
  })

  it('keeps dashes and plus signs in the version', () => {
    expect(parseBundleId('my_app@1.0.0-rc1+b2')).toEqual({
      app: 'my_app',
      version: '1.0.0-rc1+b2',
    })
  })

  it('rejects an image version and an empty string', () => {
    expect(parseBundleId('1.2')).toBeNull()
    expect(parseBundleId('')).toBeNull()
  })

  it('rejects an uppercase application name', () => {
    expect(parseBundleId('EnvSensor@0.3.0')).toBeNull()
  })
})

describe('the served list', () => {
  it('lists in the served order and steps in the apply order', () => {
    expect(targetDisplayOrder(TARGETS)).toEqual(['mainchip', 'radio', 'app'])
    expect(targetStepOrder(TARGETS)).toEqual(['radio', 'mainchip', 'app'])
  })

  it("keeps a pack's library kinds out of rollouts", () => {
    expect(isLibraryOnlyProcessor('board', TARGETS)).toBe(true)
    expect(isLibraryOnlyProcessor('mainchip', TARGETS)).toBe(false)
    expect(isLibraryOnlyProcessor('app', TARGETS)).toBe(false)
    expect(isRolloutTarget('main', TARGETS)).toBe(false)
    expect(isRolloutTarget('app', [])).toBe(true)
  })
})

describe('labels', () => {
  it('names the kinds by the served list', () => {
    expect(isAppProcessor('app')).toBe(true)
    expect(isAppProcessor('mainchip')).toBe(false)
    expect(processorLabel('mainchip', TARGETS)).toBe('Main chip')
    expect(processorLabel('app', TARGETS)).toBe('Application')
    expect(processorDescription('radio', TARGETS)).toBe('The radio.')
    expect(processorDescription('board', TARGETS)).toBeNull()
    expect(processorGroupTitle('radio', TARGETS)).toBe('Radio Firmware')
    expect(processorGroupTitle('app', TARGETS)).toBe('Applications')
  })

  it('names a kind the list does not by its id', () => {
    expect(processorLabel('board')).toBe('BOARD')
    expect(processorLabel('app')).toBe('App')
    expect(processorGroupTitle('board', TARGETS)).toBe('BOARD Firmware')
  })

  it('formats an image version and a bundle version', () => {
    expect(formatVersionLabel('mainchip', '1.2')).toBe('v1.2')
    expect(formatVersionLabel('app', 'envsensor@0.3.0')).toBe(
      'envsensor v0.3.0'
    )
    // Not a bundle id: shown as it came, never mangled.
    expect(formatVersionLabel('app', 'odd')).toBe('odd')
  })

  it('formats one target', () => {
    expect(formatTargetLabel('radio', '2.1', TARGETS)).toBe('Radio v2.1')
    expect(formatTargetLabel('radio', '2.1')).toBe('RADIO v2.1')
    expect(formatTargetLabel('app', 'envsensor@0.3.0')).toBe(
      'App envsensor v0.3.0'
    )
  })

  it('lists targets in the served order', () => {
    expect(
      formatTargetsLabel(
        { app: 'envsensor@0.3.0', radio: '2.1', mainchip: '1.3' },
        ', ',
        TARGETS
      )
    ).toBe('Main chip v1.3, Radio v2.1, Application envsensor v0.3.0')
    expect(formatTargetsLabel({ app: 'envsensor@0.3.0' }, ' / ')).toBe(
      'App envsensor v0.3.0'
    )
  })

  it('without the list, lists the images by id, then the application', () => {
    expect(
      formatTargetsLabel({ app: 'envsensor@0.3.0', radio: '2.1', mainchip: '1.3' })
    ).toBe('MAINCHIP v1.3, RADIO v2.1, App envsensor v0.3.0')
  })
})

describe('formatDeviceVersion', () => {
  it('keeps an image version as a bare string', () => {
    expect(formatDeviceVersion('mainchip', '0.3')).toBe('0.3')
  })

  it('reads a bundle as "<app> <version>"', () => {
    expect(formatDeviceVersion('app', 'envsensor@0.3.0')).toBe(
      'envsensor 0.3.0'
    )
  })

  it('treats no application ("") and a missing version as none', () => {
    expect(formatDeviceVersion('app', '')).toBeNull()
    expect(formatDeviceVersion('app', null)).toBeNull()
    expect(formatDeviceVersion('mainchip', undefined)).toBeNull()
  })
})

describe('compareProcessorsForDisplay', () => {
  it('orders the served kinds as served, then anything unknown alphabetically', () => {
    expect(
      ['app', 'zz', 'board', 'radio', 'aa', 'mainchip'].sort((a, b) =>
        compareProcessorsForDisplay(a, b, TARGETS)
      )
    ).toEqual(['mainchip', 'radio', 'app', 'aa', 'board', 'zz'])
  })

  it('without the list, orders every kind alphabetically, the bundles last', () => {
    expect(['app', 'zz', 'radio', 'aa'].sort((a, b) => compareProcessorsForDisplay(a, b))).toEqual([
      'aa',
      'radio',
      'zz',
      'app',
    ])
  })
})
