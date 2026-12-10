// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The mesh configuration API, as an app provides it.
 *
 * Each product's web app reaches its gateway through its own client (the demo
 * shell through its own tunnel-aware client, another app through the platform
 * client), so this entity names the calls it needs and the app supplies
 * them with `MeshConfigApiProvider`. The entity and the mesh settings widget
 * then work the same in every app.
 */

import { createContext, useContext, type ReactNode } from 'react'

import type {
  MeshConfigList,
  MeshJoinString,
  MeshConfigUpdate,
  MeshConfigUpdateResponse,
  MeshTuning,
  MeshTuningUpdate,
} from '../../../shared/api/generated/types.gen'

export interface MeshConfigApi {
  /** GET /gateway/meshes: every radio and the mesh it runs. */
  readonly getMeshes: () => Promise<MeshConfigList>
  /** PUT /gateway/meshes/{radio}: what the radio runs. Rejects with the gateway's problem. */
  readonly putMesh: (
    radio: string,
    body: MeshConfigUpdate
  ) => Promise<MeshConfigUpdateResponse>
  /** PUT /gateway/meshes/{radio}/tuning: how the mesh is polled. */
  readonly putTuning: (
    radio: string,
    tuning: MeshTuningUpdate
  ) => Promise<MeshTuning>
  /**
   * GET /gateway/meshes/{radio}/join-string: the string a node joins the
   * radio's Thread mesh with. It holds the network key; owners only.
   */
  readonly getJoinString: (radio: string) => Promise<MeshJoinString>
}

const MeshConfigApiContext = createContext<MeshConfigApi | null>(null)

export function MeshConfigApiProvider({
  api,
  children,
}: {
  readonly api: MeshConfigApi
  readonly children: ReactNode
}): ReactNode {
  return (
    <MeshConfigApiContext.Provider value={api}>
      {children}
    </MeshConfigApiContext.Provider>
  )
}

/** The app's API, or null where no provider is mounted (a test rendering one component, say). */
export function useOptionalMeshConfigApi(): MeshConfigApi | null {
  return useContext(MeshConfigApiContext)
}

export function useMeshConfigApi(): MeshConfigApi {
  const api = useContext(MeshConfigApiContext)
  if (!api) {
    throw new Error(
      'useMeshConfigApi: no MeshConfigApiProvider above this component'
    )
  }
  return api
}

/**
 * A rejected call's problem, whichever client threw it: its RFC 9457 `type`
 * (null when it carries none) and words to show an operator.
 */
export function problemOf(error: unknown): {
  readonly type: string | null
  readonly detail: string
} {
  const record =
    typeof error === 'object' && error !== null
      ? (error as Record<string, unknown>)
      : {}
  const type = typeof record['type'] === 'string' ? record['type'] : null
  const detail =
    typeof record['detail'] === 'string' && record['detail'] !== ''
      ? record['detail']
      : error instanceof Error
        ? error.message
        : 'Something went wrong.'
  return { type, detail }
}
