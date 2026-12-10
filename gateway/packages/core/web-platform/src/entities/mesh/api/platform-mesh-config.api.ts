// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The mesh configuration API over the platform client, for an app that uses it.
 * Kept out of the entity's barrel: the platform client brings
 * the platform's stores, which an app with its own client does not load.
 */

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import {
  zMeshConfigList,
  zMeshConfigUpdateResponse,
  zMeshJoinString,
  zMeshTuning,
} from '../../../shared/api/generated/zod.gen'
import type { MeshConfigApi } from './mesh-config.api'

const path = (radio: string) => `/gateway/meshes/${encodeURIComponent(radio)}`

export const platformMeshConfigApi: MeshConfigApi = {
  getMeshes: () => fetchResource('/gateway/meshes', zMeshConfigList),
  putMesh: (radio, body) =>
    mutateResource(path(radio), 'PUT', zMeshConfigUpdateResponse, body),
  putTuning: (radio, tuning) =>
    mutateResource(`${path(radio)}/tuning`, 'PUT', zMeshTuning, tuning),
  getJoinString: radio =>
    fetchResource(`${path(radio)}/join-string`, zMeshJoinString),
}
