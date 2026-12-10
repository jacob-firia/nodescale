// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Host networking domain types for the Networking section on the Settings page.
 */

import type { Timestamp } from '../../../shared/lib/timestamp'

// Domain mirror types — structural equivalents of generated API types.
// Domain layer cannot import from @/api/generated/; these mirror types
// allow presenters and builders to stay pure TS (no generated imports).

export type NetworkInterfaceDomainEntry = {
  readonly name: string
  readonly isUp: boolean
  readonly mac: string | null
  readonly mtu: number | null
  readonly ipv4Addresses: ReadonlyArray<string>
  readonly ipv6Addresses: ReadonlyArray<string>
  readonly carriesDefaultRoute: boolean
}

export type DnsDomainEntry = {
  readonly nameservers: ReadonlyArray<string>
  readonly searchDomains: ReadonlyArray<string>
}

export type TimeSyncDomainEntry = {
  readonly ntpServiceActive: boolean
  readonly synchronized: boolean
  readonly serverName: string | null
  readonly serverAddress: string | null
  readonly stratum: number | null
  readonly offsetSeconds: number | null
  readonly rootDistanceSeconds: number | null
  readonly pollIntervalSeconds: number | null
  readonly packetCount: number | null
  readonly configuredServers: ReadonlyArray<string>
  readonly fallbackServers: ReadonlyArray<string>
  readonly timezone: string | null
  readonly rtcPresent: boolean
  readonly rtcDevice: string | null
  readonly rtcTime: Timestamp | null
  readonly rtcOffsetSeconds: number | null
}

export type HostNetworkDomainEntry = {
  readonly hostname: string
  readonly interfaces: ReadonlyArray<NetworkInterfaceDomainEntry>
  readonly defaultGateway: string | null
  readonly dns: DnsDomainEntry
  readonly timeSync: TimeSyncDomainEntry
}

export type InterfaceRowViewModel = {
  readonly name: string
  readonly statusLabel: string
  readonly statusColor: string
  readonly addresses: ReadonlyArray<string>
  readonly detailLabel: string
  readonly isDefaultRoute: boolean
}

export type TimeSyncViewModel = {
  readonly statusLabel: string
  readonly statusColor: string
  /** Server in use, with its resolved address when that adds information. */
  readonly serverLabel: string
  readonly offsetLabel: string
  /** NTP's own bound on how wrong the offset could be. */
  readonly rootDistanceLabel: string
  readonly stratumLabel: string
  readonly pollIntervalLabel: string
  readonly packetCountLabel: string
  readonly configuredServersLabel: string
  readonly fallbackServersLabel: string
  readonly timezoneLabel: string
  readonly rtcStatusLabel: string
  readonly rtcStatusColor: string
  /** Passed through unformatted — presenters must not format Timestamps. */
  readonly rtcTime: Timestamp | null
  readonly rtcDetailLabel: string
}

export type NetworkingSectionViewModel = {
  readonly hostname: string
  readonly defaultGatewayLabel: string
  readonly nameserversLabel: string
  readonly searchDomainsLabel: string
  readonly interfaces: ReadonlyArray<InterfaceRowViewModel>
  readonly timeSync: TimeSyncViewModel
}
