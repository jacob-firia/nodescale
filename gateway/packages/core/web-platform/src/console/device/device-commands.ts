// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device's firmware command line, over the gateway.
 *
 *   POST /v1/nodes/{id}/cmd  {command}  ->  {output, durationMs}
 *
 * The gateway relays one CLI line to the node over CoAP and answers with what
 * the node printed. The terminal tab and the overview's mesh-neighbor card both
 * speak through this one hook.
 */
import { useMutation } from '@tanstack/react-query'

import { ApiError, mutateResource } from '../../shared/lib'
import { zSendCommandResponse } from '../../shared/api/generated/zod.gen'

export function useSendCommand(nodeId: string) {
  return useMutation({
    mutationFn: (command: string) =>
      mutateResource(
        `/nodes/${encodeURIComponent(nodeId)}/cmd`,
        'POST',
        zSendCommandResponse,
        { command }
      ),
  })
}

/**
 * One line for a failed command: `[status] detail` for an answer from the
 * gateway, so a timeout (504), an offline device (409) and a gateway outage
 * (503) tell themselves apart at a glance; `[error] message` for anything else.
 */
export function commandErrorLine(error: unknown): string {
  if (error instanceof ApiError) return `[${error.status}] ${error.detail}`
  return `[error] ${error instanceof Error ? error.message : 'Unknown error'}`
}
