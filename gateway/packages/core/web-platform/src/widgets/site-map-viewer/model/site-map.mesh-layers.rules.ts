// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Which meshes the overlay draws. Pure.
 *
 * A gateway runs one mesh or two (Wi-SUN and Thread), and each border router
 * draws its own graph. The operator turns each mesh's links on or off on its
 * own, so the overlay can show Wi-SUN, Thread, or both. The store keeps one
 * master switch (`meshOverlayVisible`, which a one-mesh gateway's single tile
 * drives) and the radios switched off beneath it (`hiddenMeshes`), so turning
 * the master on again restores the last choice of meshes rather than a guess.
 */

export interface MeshLayerState {
  readonly meshOverlayVisible: boolean
  readonly hiddenMeshes: readonly string[]
}

/**
 * The meshes to draw: radio names, or `null` for "the gateway's only mesh"
 * (a one-mesh gateway names no radio, and the topology route then draws its
 * first). `radios` is null on a one-mesh gateway.
 */
export function drawnMeshes(
  state: MeshLayerState,
  radios: readonly string[] | null
): readonly (string | null)[] {
  if (!state.meshOverlayVisible) return []
  if (radios === null) return [null]
  return radios.filter(r => !state.hiddenMeshes.includes(r))
}

/** Whether one mesh's links are on the map (`null`: the only mesh). */
export function isMeshDrawn(
  state: MeshLayerState,
  radio: string | null
): boolean {
  return (
    state.meshOverlayVisible &&
    (radio === null || !state.hiddenMeshes.includes(radio))
  )
}

/**
 * Turn one mesh's links on or off. Off for the last mesh drawn switches the
 * overlay off and forgets the hidden list, so the next "on" for any mesh
 * starts from that mesh alone; on while the overlay is off draws that mesh
 * alone.
 */
export function toggleMeshLayer(
  state: MeshLayerState,
  radio: string | null,
  radios: readonly string[] | null
): MeshLayerState {
  if (radio === null || radios === null) {
    return { meshOverlayVisible: !state.meshOverlayVisible, hiddenMeshes: [] }
  }
  if (!state.meshOverlayVisible) {
    return {
      meshOverlayVisible: true,
      hiddenMeshes: radios.filter(r => r !== radio),
    }
  }
  if (state.hiddenMeshes.includes(radio)) {
    return {
      meshOverlayVisible: true,
      hiddenMeshes: state.hiddenMeshes.filter(r => r !== radio),
    }
  }
  const hidden = [...state.hiddenMeshes, radio]
  return radios.every(r => hidden.includes(r))
    ? { meshOverlayVisible: false, hiddenMeshes: [] }
    : { meshOverlayVisible: true, hiddenMeshes: hidden }
}
