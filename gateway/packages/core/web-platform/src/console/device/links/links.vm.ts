// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device's links, as the Links card shows them. Pure, so the rows are
 * unit-testable without rendering.
 *
 * A link is one radio's presence on one mesh. A node with two radios is one
 * device whichever radio it uses: on Wi-SUN it is reached through its main
 * (radio) processor, on Thread through its co-processor, and the link it left
 * stays listed, inactive, with when it was last heard (`gateway-server/src/mesh/device_links.py`).
 */
import type { Timestamp } from '@iot/ui/shared/lib/timestamp'
import {
  meshLabel,
  type MeshProtocol,
} from '../../../shared/lib/mesh-protocol'

export interface DeviceLink {
  readonly mesh: string
  readonly linkMac: string
  readonly address: string
  readonly active: boolean
  readonly lastHeard: Timestamp | null
}

export interface DeviceLinkRow {
  readonly key: string
  /** "Thread", "Wi-SUN", or the radio while its protocol is unknown. */
  readonly mesh: string
  /** The radio's MAC, or a dash when it is the device's own node ID. */
  readonly linkMac: string
  readonly address: string
  readonly active: boolean
  /** "Active", or "Left" for a link the device has moved off. */
  readonly state: string
  /** Local date and time, or a dash when never heard. */
  readonly lastHeard: string
}

/**
 * Rows in the order served: the active link first, then the most recently heard.
 *
 * A link whose MAC is the device's node ID (the radio the device was first
 * heard on) shows a dash: the Device card already gives that ID, and repeating
 * it here hides the one row whose MAC differs, a two-radio node's second radio.
 */
export function toDeviceLinkRows(
  links: ReadonlyArray<DeviceLink>,
  protocols: ReadonlyMap<string, MeshProtocol | null>,
  {
    deviceId = null,
    formatTime = at => at.format('datetime'),
  }: {
    readonly deviceId?: string | null
    readonly formatTime?: (at: Timestamp) => string
  } = {}
): DeviceLinkRow[] {
  return links.map(link => ({
    key: `${link.mesh}/${link.linkMac}`,
    mesh: meshLabel(link.mesh, protocols.get(link.mesh)),
    linkMac: link.linkMac === deviceId ? '—' : link.linkMac,
    address: link.address,
    active: link.active,
    state: link.active ? 'Active' : 'Left',
    lastHeard: link.lastHeard ? formatTime(link.lastHeard) : '—',
  }))
}
