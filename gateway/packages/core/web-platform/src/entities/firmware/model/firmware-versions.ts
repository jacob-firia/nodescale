// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A node's running versions, one row per image target.
 *
 * Pure TypeScript: zero React, zero Zod, zero npm imports.
 *
 * The gateway reports each node's versions by image-target id
 * (`firmwareVersions`, null for one not reported yet), and serves the targets
 * with their labels and descriptions. A row per served image target, in the
 * served order; an id the node reports that the list does not name follows,
 * by its id. Without the list, a row per reported id.
 */

import {
  imageTargets,
  processorDescription,
  processorLabel,
  type ServedTargets,
} from './firmware-processor'

export interface FirmwareVersionRow {
  readonly id: string
  /** The served label ("Main chip"), else the id in capitals. */
  readonly label: string
  /** The served sentence on what the chip does; null when there is none. */
  readonly description: string | null
  readonly version: number | null
}

export function toFirmwareVersionRows(
  versions: Readonly<Record<string, number | null>> | null | undefined,
  targets: ServedTargets
): FirmwareVersionRow[] {
  const reported = versions ?? {}
  const ids = imageTargets(targets).map(t => t.id)
  for (const id of Object.keys(reported)) if (!ids.includes(id)) ids.push(id)
  return ids.map(id => ({
    id,
    label: processorLabel(id, targets),
    description: processorDescription(id, targets),
    version: reported[id] ?? null,
  }))
}
