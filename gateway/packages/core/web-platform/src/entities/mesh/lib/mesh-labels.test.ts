// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import { meshOfViewModel, toMeshLabels } from './mesh-labels'

describe('toMeshLabels', () => {
  test('one running mesh names nothing', () => {
    expect(
      toMeshLabels([
        { radio: 'subghz', protocol: 'wisun' },
        { radio: '2p4ghz', protocol: 'off' },
      ])
    ).toBeNull()
  })

  test('two running meshes are each named by protocol', () => {
    const labels = toMeshLabels([
      { radio: 'subghz', protocol: 'wisun' },
      { radio: '2p4ghz', protocol: 'thread' },
    ])
    expect(labels?.get('subghz')).toBe('Wi-SUN')
    expect(labels?.get('2p4ghz')).toBe('Thread')
  })
})

describe('meshOfViewModel', () => {
  test('reads the mesh of any kind of view model', () => {
    expect(meshOfViewModel({ id: 'N-1', mesh: '2p4ghz' })).toBe('2p4ghz')
  })

  test('null for a view model without one, or no view model', () => {
    expect(meshOfViewModel({ id: 'N-1', mesh: null })).toBeNull()
    expect(meshOfViewModel(undefined)).toBeNull()
  })
})
