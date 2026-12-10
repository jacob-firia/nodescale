// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  drawnMeshes,
  isMeshDrawn,
  toggleMeshLayer,
  type MeshLayerState,
} from './site-map.mesh-layers.rules'

const RADIOS = ['subghz', '2p4ghz']
const OFF: MeshLayerState = { meshOverlayVisible: false, hiddenMeshes: [] }

describe('mesh layers on a gateway running two meshes', () => {
  it('draws only the mesh first turned on', () => {
    const s = toggleMeshLayer(OFF, '2p4ghz', RADIOS)
    expect(drawnMeshes(s, RADIOS)).toEqual(['2p4ghz'])
    expect(isMeshDrawn(s, 'subghz')).toBe(false)
  })

  it('draws both once the second is turned on', () => {
    const s = toggleMeshLayer(
      toggleMeshLayer(OFF, '2p4ghz', RADIOS),
      'subghz',
      RADIOS
    )
    expect(drawnMeshes(s, RADIOS)).toEqual(RADIOS)
  })

  it('switches the overlay off with the last mesh, and forgets the choice', () => {
    const one = toggleMeshLayer(OFF, 'subghz', RADIOS)
    const none = toggleMeshLayer(one, 'subghz', RADIOS)
    expect(none).toEqual(OFF)
    expect(drawnMeshes(none, RADIOS)).toEqual([])
  })

  it('reads an overlay saved on with nothing hidden as both meshes', () => {
    const saved = { meshOverlayVisible: true, hiddenMeshes: [] }
    expect(drawnMeshes(saved, RADIOS)).toEqual(RADIOS)
  })

  it('ignores a hidden radio the gateway no longer runs', () => {
    const saved = { meshOverlayVisible: true, hiddenMeshes: ['gone'] }
    expect(drawnMeshes(saved, RADIOS)).toEqual(RADIOS)
  })
})

describe('mesh layers on a one-mesh gateway', () => {
  it('turns the only mesh on and off, naming no radio', () => {
    const on = toggleMeshLayer(OFF, null, null)
    expect(drawnMeshes(on, null)).toEqual([null])
    expect(isMeshDrawn(on, null)).toBe(true)
    expect(toggleMeshLayer(on, null, null)).toEqual(OFF)
  })
})
