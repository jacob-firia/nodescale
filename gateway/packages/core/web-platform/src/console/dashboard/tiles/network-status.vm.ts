// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Network view models for the console's dashboard. The gateway's links: each
 * radio's state from the gateway status's `meshes`, resolved to an ISA-101 tone
 * (the Mesh Network card's status chips). The gateway host's LAN
 * (`GET /system/network`): its name, the link that carries its default route
 * and that link's address, and the router (the Network card). Pure and
 * unit-testable.
 */

import type {
  CoreNetworkStatus,
  HostNetworkInfo,
  MeshStatus,
} from '../../../shared/api/generated/types.gen'
import {
  MESH_LINK_LABEL,
  meshLabel,
  meshLinkStatus,
  type MeshLinkStatus,
} from '../../../shared/lib/mesh-protocol'
import type { Tone } from '../../ui/tones'

export interface ServiceStatusVm {
  readonly label: string
  readonly statusLabel: string
  readonly tone: Tone
}

export interface NetworkStatusViewModel {
  readonly services: readonly ServiceStatusVm[]
  readonly hasData: boolean
}

/** A radio's link status (`meshLinkStatus`) → tone. */
const LINK_TONE: Readonly<Record<MeshLinkStatus, Tone>> = {
  up: 'normal',
  down: 'critical',
  off: 'neutral',
}

/**
 * The gateway's links as status chips: one per radio. The mesh's own service
 * state is left out: the Mesh Network card, where these chips sit, already
 * says whether the mesh is up.
 */
export function toNetworkStatusViewModel(
  network: CoreNetworkStatus | undefined,
  meshes: ReadonlyArray<Pick<MeshStatus, 'radio' | 'protocol' | 'state'>> = []
): NetworkStatusViewModel {
  const radios = meshes.map(mesh => {
    const link = meshLinkStatus(mesh.state)
    return {
      label: meshLabel(mesh.radio, mesh.protocol),
      statusLabel: MESH_LINK_LABEL[link],
      tone: LINK_TONE[link],
    }
  })
  return { services: radios, hasData: network !== undefined }
}

export interface LanRowVm {
  readonly label: string
  readonly value: string
  /** Render the value in a monospace face (addresses). */
  readonly mono?: boolean
}

/** A link's kind from its interface name: `wlan0` → Wi-Fi, `eth0` → Ethernet. */
function linkKind(name: string): string {
  if (/^(wlan|wl)/.test(name)) return 'Wi-Fi'
  if (/^(eth|en)/.test(name)) return 'Ethernet'
  return name
}

/**
 * The gateway host's LAN, as a few rows: its hostname, the link carrying the
 * default route (named by kind and interface), that link's IPv4 address, and
 * the router. Empty without the host's report.
 */
export function toLanRows(
  host:
    | Pick<HostNetworkInfo, 'hostname' | 'defaultGateway' | 'interfaces'>
    | undefined
): LanRowVm[] {
  if (!host) return []
  const rows: LanRowVm[] = [{ label: 'Hostname', value: host.hostname }]
  const link = host.interfaces.find(i => i.carriesDefaultRoute && i.isUp)
  if (link) {
    rows.push({ label: 'Link', value: `${linkKind(link.name)} (${link.name})` })
    const address = link.ipv4Addresses[0]
    if (address) {
      rows.push({
        label: 'IP address',
        value: address.split('/')[0]!,
        mono: true,
      })
    }
  } else {
    rows.push({ label: 'Link', value: 'No default route' })
  }
  if (host.defaultGateway) {
    rows.push({ label: 'Router', value: host.defaultGateway, mono: true })
  }
  return rows
}
