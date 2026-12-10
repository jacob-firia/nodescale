// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MeshBadge: the mesh a node is on, shown only where it tells nodes apart.
 */

import { Badge } from '@mantine/core'

import { useMeshes } from '../api/use-meshes'
import { toMeshLabels } from '../lib/mesh-labels'

/** The gateway's mesh labels by radio; null while fewer than two meshes run. */
export function useMeshLabels(): ReadonlyMap<string, string> | null {
  const { data } = useMeshes()
  return data ? toMeshLabels(data.meshes) : null
}

interface MeshBadgeProps {
  /** The radio whose mesh polls the node (the view model's `mesh`). */
  readonly mesh: string | null | undefined
}

/** Renders nothing on a one-mesh gateway, or for a node not polled yet. */
export function MeshBadge({ mesh }: MeshBadgeProps): React.ReactElement | null {
  const labels = useMeshLabels()
  const label = mesh ? labels?.get(mesh) : undefined
  if (!label) return null
  return (
    // A span, so it can sit inside a line of text (a card's type label).
    <Badge
      component="span"
      size="sm"
      variant="light"
      color="gray"
      aria-label={`Mesh: ${label}`}
    >
      {label}
    </Badge>
  )
}
