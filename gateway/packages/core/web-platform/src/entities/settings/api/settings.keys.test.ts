// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect } from 'vitest'
import { gatewayKeys } from './settings.keys'

describe('gatewayKeys', () => {
  test('all is a stable root tuple', () => {
    expect(gatewayKeys.all).toEqual(['gateway'])
  })

  test('info returns scoped key', () => {
    expect(gatewayKeys.info()).toEqual(['gateway', 'info'])
  })

  test('settings returns scoped key', () => {
    expect(gatewayKeys.settings()).toEqual(['gateway', 'settings'])
  })

  test('network is scoped to the radio', () => {
    expect(gatewayKeys.network('subghz')).toEqual([
      'gateway',
      'meshes',
      'subghz',
      'network',
    ])
    expect(gatewayKeys.network('subghz')).not.toEqual(
      gatewayKeys.network('2g4')
    )
  })

  test('network rename keys sit under the network key', () => {
    expect(gatewayKeys.networkRename('subghz')).toEqual([
      ...gatewayKeys.network('subghz'),
      'rename',
    ])
    expect(gatewayKeys.networkRenameDevices('subghz')).toEqual([
      ...gatewayKeys.networkRename('subghz'),
      'devices',
    ])
  })

  test('all factory keys are prefixed with the root', () => {
    expect(gatewayKeys.info()[0]).toBe('gateway')
    expect(gatewayKeys.settings()[0]).toBe('gateway')
    expect(gatewayKeys.network('subghz')[0]).toBe('gateway')
  })

  test('each factory key is unique', () => {
    const keys = [
      gatewayKeys.info(),
      gatewayKeys.settings(),
      gatewayKeys.network('subghz'),
    ].map(k => JSON.stringify(k))

    const unique = new Set(keys)
    expect(unique.size).toBe(keys.length)
  })
})
