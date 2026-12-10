// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Which mesh a node is on, named for an operator.
 *
 * A node's view model carries the radio whose mesh polls it. On a gateway
 * running one mesh that is every node's, and naming it on each row is noise;
 * with two, each node is badged with its mesh's protocol.
 */

import type { MeshConfig } from '../../../shared/api/generated/types.gen'
import { meshLabel } from '../../../shared/lib/mesh-protocol'

/** Radio to label, for the meshes that run; null when fewer than two run. */
export function toMeshLabels(
  meshes: ReadonlyArray<Pick<MeshConfig, 'radio' | 'protocol'>>
): ReadonlyMap<string, string> | null {
  const running = meshes.filter(m => m.protocol !== 'off')
  if (running.length < 2) return null
  return new Map(running.map(m => [m.radio, meshLabel(m.radio, m.protocol)]))
}

/** The `mesh` a device view model carries, from a view model of any kind; null when it has none. */
export function meshOfViewModel(vm: unknown): string | null {
  if (typeof vm !== 'object' || vm === null) return null
  const mesh = (vm as Record<string, unknown>)['mesh']
  return typeof mesh === 'string' ? mesh : null
}
