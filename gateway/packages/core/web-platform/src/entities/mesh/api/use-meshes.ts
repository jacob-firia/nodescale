// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/** Every radio the gateway has, and the mesh each one runs. */

import { useQuery } from '@tanstack/react-query'

import type { MeshConfigList } from '../../../shared/api/generated/types.gen'
import { useOptionalMeshConfigApi } from './mesh-config.api'
import { meshConfigKeys } from './mesh-config.keys'

const NO_MESHES: () => Promise<MeshConfigList> = () =>
  Promise.resolve({ meshes: [] })

/**
 * The query idles where no `MeshConfigApiProvider` is mounted, so a mesh
 * badge rendered on its own shows nothing rather than failing. `enabled: false`
 * idles it too, for a reader that needs the meshes only some of the time.
 */
export function useMeshes({ enabled = true }: { enabled?: boolean } = {}) {
  const api = useOptionalMeshConfigApi()
  return useQuery({
    queryKey: meshConfigKeys.all,
    queryFn: api?.getMeshes ?? NO_MESHES,
    enabled: enabled && api !== null,
    staleTime: 1000 * 60 * 5, // 5 minutes: changes only when someone saves
  })
}
