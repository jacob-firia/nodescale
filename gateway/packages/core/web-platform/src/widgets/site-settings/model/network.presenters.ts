// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure presenter: transforms host network API data into NetworkingSectionViewModel.
 */
import type {
  HostNetworkDomainEntry,
  InterfaceRowViewModel,
  NetworkInterfaceDomainEntry,
  NetworkingSectionViewModel,
  TimeSyncDomainEntry,
  TimeSyncViewModel,
} from './network.types'
import { REDACTED, anyRedacted, isRedacted } from '../../../shared/lib/redacted'

const NONE = 'None'
const UNKNOWN = 'Unknown'

/** The kernel rewrites the RTC every 11 minutes, so a healthy chip tracks closely. */
const RTC_HEALTHY_DRIFT_S = 2
const RTC_WARN_DRIFT_S = 60

function formatOffset(seconds: number | null): string {
  if (seconds === null) return UNKNOWN
  const ms = seconds * 1000
  if (Math.abs(ms) < 1000) return `${ms >= 0 ? '+' : ''}${ms.toFixed(1)} ms`
  return `${seconds >= 0 ? '+' : ''}${seconds.toFixed(2)} s`
}

/** Like formatOffset but for magnitudes, which carry no sign. */
function formatMagnitude(seconds: number | null): string {
  if (seconds === null) return UNKNOWN
  const ms = seconds * 1000
  return ms < 1000 ? `${ms.toFixed(1)} ms` : `${seconds.toFixed(2)} s`
}

function formatDuration(seconds: number | null): string {
  if (seconds === null) return UNKNOWN
  if (seconds < 60) return `${Math.round(seconds)} s`
  const minutes = Math.floor(seconds / 60)
  const remainder = Math.round(seconds - minutes * 60)
  return remainder === 0 ? `${minutes} min` : `${minutes} min ${remainder} s`
}

/** A hidden list (the server sends one marker for it) shows as the marker alone. */
function joinOrNone(values: ReadonlyArray<string>): string {
  if (anyRedacted(values)) return REDACTED
  return values.length > 0 ? values.join(', ') : NONE
}

/**
 * An interface's addresses. Hidden IPv4 and IPv6 lists each arrive as one
 * marker; they show as a single marker, so nothing reads as two addresses.
 */
function interfaceAddresses(
  entry: NetworkInterfaceDomainEntry
): ReadonlyArray<string> {
  const addresses = [...entry.ipv4Addresses, ...entry.ipv6Addresses]
  return anyRedacted(addresses) ? [REDACTED] : addresses
}

/** The NTP server, with its resolved address when that adds information. */
function serverLabelOf(entry: TimeSyncDomainEntry): string {
  const { serverName, serverAddress } = entry
  if (serverName === null) return UNKNOWN
  if (isRedacted(serverName)) return REDACTED
  // A hidden address adds nothing next to the name.
  if (
    serverAddress === null ||
    isRedacted(serverAddress) ||
    serverAddress === serverName
  ) {
    return serverName
  }
  return `${serverName} (${serverAddress})`
}

function toInterfaceRow(
  entry: NetworkInterfaceDomainEntry
): InterfaceRowViewModel {
  const addresses = interfaceAddresses(entry)
  const details: string[] = []
  if (entry.mac) details.push(entry.mac)
  if (entry.mtu !== null) details.push(`MTU ${entry.mtu}`)

  return {
    name: entry.name,
    statusLabel: entry.isUp ? 'Up' : 'Down',
    statusColor: entry.isUp ? 'green' : 'gray',
    addresses,
    detailLabel: details.join(' · '),
    isDefaultRoute: entry.carriesDefaultRoute,
  }
}

function toTimeSyncViewModel(entry: TimeSyncDomainEntry): TimeSyncViewModel {
  const statusLabel = !entry.ntpServiceActive
    ? 'NTP service inactive'
    : entry.synchronized
      ? 'Synchronized'
      : 'Not synchronized'
  const statusColor = !entry.ntpServiceActive
    ? 'red'
    : entry.synchronized
      ? 'green'
      : 'yellow'

  const serverLabel = serverLabelOf(entry)

  const drift = entry.rtcOffsetSeconds
  const absDrift = drift === null ? null : Math.abs(drift)
  const rtcStatusLabel = !entry.rtcPresent
    ? 'Not detected'
    : absDrift === null
      ? UNKNOWN
      : absDrift <= RTC_HEALTHY_DRIFT_S
        ? 'Tracking system clock'
        : absDrift <= RTC_WARN_DRIFT_S
          ? 'Drifting'
          : 'Out of sync'
  const rtcStatusColor = !entry.rtcPresent
    ? 'red'
    : absDrift === null
      ? 'gray'
      : absDrift <= RTC_HEALTHY_DRIFT_S
        ? 'green'
        : absDrift <= RTC_WARN_DRIFT_S
          ? 'yellow'
          : 'red'

  const rtcDetails: string[] = []
  if (entry.rtcDevice) rtcDetails.push(entry.rtcDevice)
  if (drift !== null) rtcDetails.push(`offset ${formatOffset(drift)}`)

  return {
    statusLabel,
    statusColor,
    serverLabel,
    offsetLabel: formatOffset(entry.offsetSeconds),
    rootDistanceLabel: formatMagnitude(entry.rootDistanceSeconds),
    stratumLabel: entry.stratum === null ? UNKNOWN : String(entry.stratum),
    pollIntervalLabel: formatDuration(entry.pollIntervalSeconds),
    packetCountLabel:
      entry.packetCount === null ? UNKNOWN : String(entry.packetCount),
    configuredServersLabel: joinOrNone(entry.configuredServers),
    fallbackServersLabel: joinOrNone(entry.fallbackServers),
    timezoneLabel: entry.timezone ?? UNKNOWN,
    rtcStatusLabel,
    rtcStatusColor,
    rtcTime: entry.rtcTime,
    rtcDetailLabel: rtcDetails.join(' · '),
  }
}

export function toNetworkingSectionViewModel(
  host: HostNetworkDomainEntry
): NetworkingSectionViewModel {
  return {
    hostname: host.hostname,
    defaultGatewayLabel: host.defaultGateway ?? UNKNOWN,
    nameserversLabel: joinOrNone(host.dns.nameservers),
    searchDomainsLabel: joinOrNone(host.dns.searchDomains),
    interfaces: host.interfaces.map(toInterfaceRow),
    timeSync: toTimeSyncViewModel(host.timeSync),
  }
}
