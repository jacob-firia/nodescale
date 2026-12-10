// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'

import { useCan } from '../../../shared/hooks/use-can'

import { commandErrorLine, useSendCommand } from '../device-commands'
import { MeshNeighborsCard, type MeshNeighborsState } from './MeshNeighborsCard'
import { parseNeighborReport } from './neighbors.vm'

/** The command that prints the node's neighbor table. */
export const NEIGHBORS_COMMAND = 'nb'

/** Runs `nb` through the device's command line and shows what came back. */
export function MeshNeighborsContainer({
  deviceId,
  isOnline,
}: {
  readonly deviceId: string
  readonly isOnline: boolean
}): ReactElement {
  const command = useSendCommand(deviceId)
  // `nb` runs on the node's command line, which only an owner may use.
  const canRead = useCan('POST /api/v1/nodes/{node_id}/cmd')

  const state: MeshNeighborsState = command.isPending
    ? { status: 'reading' }
    : command.isError
      ? { status: 'failed', errorLine: commandErrorLine(command.error) }
      : command.data
        ? {
            status: 'read',
            report: parseNeighborReport(command.data.output),
            caption: `Read ${new Date(command.submittedAt).toLocaleTimeString()} · ${command.data.durationMs} ms`,
          }
        : { status: 'idle' }

  return (
    <MeshNeighborsCard
      state={state}
      isOnline={isOnline}
      canRead={canRead}
      onRead={() => command.mutate(NEIGHBORS_COMMAND)}
    />
  )
}
