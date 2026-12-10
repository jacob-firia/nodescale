// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useMemo, type ReactElement } from 'react'
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { useMeshes } from '../../../entities/mesh'
import type { MeshProtocol } from '../../../shared/lib/mesh-protocol'

import { fetchResource } from '../../../shared/lib'
import { zDeviceLinkView } from '../../../shared/api/generated/zod.gen'
import { DeviceLinksCard } from './DeviceLinksCard'
import { toDeviceLinkRows } from './links.vm'

const POLL_MS = 15_000

export function deviceLinksKey(id: string) {
  return ['device', id, 'links'] as const
}

/** GET /nodes/{id}/links, at the device page's 15 s cadence. */
export function DeviceLinksContainer({
  nodeId,
  deviceId = null,
}: {
  readonly nodeId: string
  /** The device's MAC, which a link's MAC repeats for its first radio. */
  readonly deviceId?: string | null
}): ReactElement {
  const links = useQuery({
    queryKey: deviceLinksKey(nodeId),
    queryFn: () =>
      fetchResource(
        `/nodes/${encodeURIComponent(nodeId)}/links`,
        z.array(zDeviceLinkView)
      ),
    refetchInterval: POLL_MS,
    staleTime: POLL_MS - 1000,
  })
  const { data: meshes } = useMeshes()

  const rows = useMemo(() => {
    const protocols = new Map<string, MeshProtocol | null>(
      (meshes?.meshes ?? []).map(m => [
        m.radio,
        m.protocol === 'off' ? null : m.protocol,
      ])
    )
    return toDeviceLinkRows(links.data ?? [], protocols, { deviceId })
  }, [links.data, meshes, deviceId])

  return (
    <DeviceLinksCard
      rows={rows}
      loading={links.isPending}
      failed={links.isError}
    />
  )
}
