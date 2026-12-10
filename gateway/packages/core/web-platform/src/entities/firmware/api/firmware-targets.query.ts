// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The served firmware-target list as a TanStack query, over whichever client
 * carries it. The platform's hook (`useFirmwareTargets`) and the firmware
 * screens (through the app's `FirmwareApi`) share one key, so the list is
 * fetched once.
 */

import type { FirmwareTarget } from '../../../shared/api/generated/types.gen'
import { zFirmwareTargetsResponse } from '../../../shared/api/generated/zod.gen'

export const firmwareTargetsKey = ['firmware', 'targets'] as const

/** The list changes only when the gateway's packs do, which takes a restart. */
export const FIRMWARE_TARGETS_STALE_MS = 30 * 60 * 1000

/** GET /firmware/targets through `get`, which returns the envelope's `data` unparsed. */
export function firmwareTargetsQuery(get: (path: string) => Promise<unknown>) {
  return {
    queryKey: firmwareTargetsKey,
    queryFn: async (): Promise<FirmwareTarget[]> =>
      zFirmwareTargetsResponse.parse(await get('/firmware/targets')).targets,
    staleTime: FIRMWARE_TARGETS_STALE_MS,
  }
}
