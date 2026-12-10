// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { toNetworkingSectionViewModel } from './network.presenters'
import type {
  HostNetworkDomainEntry,
  TimeSyncDomainEntry,
} from './network.types'

const healthyTimeSync: TimeSyncDomainEntry = {
  ntpServiceActive: true,
  synchronized: true,
  serverName: 'time.cloudflare.com',
  serverAddress: '2606:4700:f1::123',
  stratum: 3,
  offsetSeconds: -0.0032,
  rootDistanceSeconds: 0.0176,
  pollIntervalSeconds: 2048,
  packetCount: 635,
  configuredServers: ['time.cloudflare.com', 'time.google.com'],
  fallbackServers: ['0.debian.pool.ntp.org'],
  timezone: 'America/Chicago',
  rtcPresent: true,
  rtcDevice: 'rtc-abx80x 0-0069',
  rtcTime: null,
  rtcOffsetSeconds: 0.37,
}

function makeHost(
  overrides: Partial<HostNetworkDomainEntry> = {}
): HostNetworkDomainEntry {
  return {
    hostname: 'gw-lab-1',
    interfaces: [],
    defaultGateway: '192.168.1.254',
    dns: { nameservers: ['192.168.1.254'], searchDomains: ['example.net'] },
    timeSync: healthyTimeSync,
    ...overrides,
  }
}

describe('host fields', () => {
  it('passes through hostname, gateway, and DNS', () => {
    const vm = toNetworkingSectionViewModel(makeHost())

    expect(vm.hostname).toBe('gw-lab-1')
    expect(vm.defaultGatewayLabel).toBe('192.168.1.254')
    expect(vm.nameserversLabel).toBe('192.168.1.254')
    expect(vm.searchDomainsLabel).toBe('example.net')
  })

  it('reports missing gateway and empty DNS legibly', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        defaultGateway: null,
        dns: { nameservers: [], searchDomains: [] },
      })
    )

    expect(vm.defaultGatewayLabel).toBe('Unknown')
    expect(vm.nameserversLabel).toBe('None')
    expect(vm.searchDomainsLabel).toBe('None')
  })
})

describe('interface rows', () => {
  it('combines IPv4 and IPv6 and marks the default route', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        interfaces: [
          {
            name: 'eth0',
            isUp: true,
            mac: '00:00:5e:00:53:01',
            mtu: 1500,
            ipv4Addresses: ['192.168.1.231/24'],
            ipv6Addresses: ['fe80::4df:c05e:dda1:9507/64'],
            carriesDefaultRoute: true,
          },
        ],
      })
    )

    const [eth0] = vm.interfaces
    expect(eth0?.statusLabel).toBe('Up')
    expect(eth0?.statusColor).toBe('green')
    expect(eth0?.addresses).toEqual([
      '192.168.1.231/24',
      'fe80::4df:c05e:dda1:9507/64',
    ])
    expect(eth0?.detailLabel).toBe('00:00:5e:00:53:01 · MTU 1500')
    expect(eth0?.isDefaultRoute).toBe(true)
  })

  it('renders a down interface with no addresses', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        interfaces: [
          {
            name: 'wlan0',
            isUp: false,
            mac: null,
            mtu: 1500,
            ipv4Addresses: [],
            ipv6Addresses: [],
            carriesDefaultRoute: false,
          },
        ],
      })
    )

    const [wlan0] = vm.interfaces
    expect(wlan0?.statusLabel).toBe('Down')
    expect(wlan0?.statusColor).toBe('gray')
    expect(wlan0?.addresses).toEqual([])
    expect(wlan0?.detailLabel).toBe('MTU 1500')
  })
})

describe('time sync status', () => {
  it('reports a healthy synchronized clock', () => {
    const vm = toNetworkingSectionViewModel(makeHost())

    expect(vm.timeSync.statusLabel).toBe('Synchronized')
    expect(vm.timeSync.statusColor).toBe('green')
    expect(vm.timeSync.serverLabel).toBe(
      'time.cloudflare.com (2606:4700:f1::123)'
    )
    expect(vm.timeSync.stratumLabel).toBe('3')
    expect(vm.timeSync.packetCountLabel).toBe('635')
  })

  it('renders root distance as an unsigned magnitude', () => {
    const vm = toNetworkingSectionViewModel(makeHost())

    // Root distance is a bound, not a signed correction — no leading '+'.
    expect(vm.timeSync.rootDistanceLabel).toBe('17.6 ms')
  })

  it('distinguishes an inactive service from an unsynchronized clock', () => {
    const inactive = toNetworkingSectionViewModel(
      makeHost({
        timeSync: {
          ...healthyTimeSync,
          ntpServiceActive: false,
          synchronized: false,
        },
      })
    )
    expect(inactive.timeSync.statusLabel).toBe('NTP service inactive')
    expect(inactive.timeSync.statusColor).toBe('red')

    const unsynced = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, synchronized: false } })
    )
    expect(unsynced.timeSync.statusLabel).toBe('Not synchronized')
    expect(unsynced.timeSync.statusColor).toBe('yellow')
  })

  it('does not repeat the server name when it equals the address', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        timeSync: {
          ...healthyTimeSync,
          serverName: '192.168.1.254',
          serverAddress: '192.168.1.254',
        },
      })
    )

    expect(vm.timeSync.serverLabel).toBe('192.168.1.254')
  })

  it('formats sub-second offsets in milliseconds and larger ones in seconds', () => {
    const ms = toNetworkingSectionViewModel(makeHost())
    expect(ms.timeSync.offsetLabel).toBe('-3.2 ms')

    const big = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, offsetSeconds: 12.5 } })
    )
    expect(big.timeSync.offsetLabel).toBe('+12.50 s')
  })

  it('formats the poll interval as minutes and seconds', () => {
    const backedOff = toNetworkingSectionViewModel(makeHost())
    // 2048s is timesyncd's maximum poll interval — the healthy steady state.
    expect(backedOff.timeSync.pollIntervalLabel).toBe('34 min 8 s')

    const fresh = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, pollIntervalSeconds: 32 } })
    )
    expect(fresh.timeSync.pollIntervalLabel).toBe('32 s')
  })

  it('reports unknown rather than a bogus value when D-Bus gave nothing', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        timeSync: {
          ...healthyTimeSync,
          serverName: null,
          serverAddress: null,
          stratum: null,
          offsetSeconds: null,
          rootDistanceSeconds: null,
          pollIntervalSeconds: null,
          packetCount: null,
          timezone: null,
          configuredServers: [],
          fallbackServers: [],
        },
      })
    )

    expect(vm.timeSync.serverLabel).toBe('Unknown')
    expect(vm.timeSync.stratumLabel).toBe('Unknown')
    expect(vm.timeSync.offsetLabel).toBe('Unknown')
    expect(vm.timeSync.rootDistanceLabel).toBe('Unknown')
    expect(vm.timeSync.pollIntervalLabel).toBe('Unknown')
    expect(vm.timeSync.packetCountLabel).toBe('Unknown')
    expect(vm.timeSync.timezoneLabel).toBe('Unknown')
    expect(vm.timeSync.configuredServersLabel).toBe('None')
  })
})

describe('hardware clock health', () => {
  it('calls a closely-tracking RTC healthy', () => {
    const vm = toNetworkingSectionViewModel(makeHost())

    expect(vm.timeSync.rtcStatusLabel).toBe('Tracking system clock')
    expect(vm.timeSync.rtcStatusColor).toBe('green')
    expect(vm.timeSync.rtcDetailLabel).toBe(
      'rtc-abx80x 0-0069 · offset +370.0 ms'
    )
  })

  it('escalates as drift grows', () => {
    const drifting = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, rtcOffsetSeconds: 30 } })
    )
    expect(drifting.timeSync.rtcStatusLabel).toBe('Drifting')
    expect(drifting.timeSync.rtcStatusColor).toBe('yellow')

    const wrong = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, rtcOffsetSeconds: -3600 } })
    )
    expect(wrong.timeSync.rtcStatusLabel).toBe('Out of sync')
    expect(wrong.timeSync.rtcStatusColor).toBe('red')
  })

  it('flags an absent RTC as a fault, not as unknown', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        timeSync: {
          ...healthyTimeSync,
          rtcPresent: false,
          rtcDevice: null,
          rtcOffsetSeconds: null,
        },
      })
    )

    expect(vm.timeSync.rtcStatusLabel).toBe('Not detected')
    expect(vm.timeSync.rtcStatusColor).toBe('red')
  })

  it('reports unknown when the RTC exists but its offset could not be read', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, rtcOffsetSeconds: null } })
    )

    expect(vm.timeSync.rtcStatusLabel).toBe('Unknown')
    expect(vm.timeSync.rtcStatusColor).toBe('gray')
    expect(vm.timeSync.rtcDetailLabel).toBe('rtc-abx80x 0-0069')
  })
})

describe('values hidden from a viewer', () => {
  const H = '••••••'

  it('shows a hidden list as one marker, not as entries', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({
        dns: { nameservers: [H], searchDomains: [H] },
        timeSync: {
          ...healthyTimeSync,
          configuredServers: [H],
          fallbackServers: [H],
        },
        interfaces: [
          {
            name: 'eth0',
            isUp: true,
            mac: H,
            mtu: null,
            ipv4Addresses: [H],
            ipv6Addresses: [H],
            carriesDefaultRoute: true,
          },
        ],
      })
    )
    expect(vm.nameserversLabel).toBe(H)
    expect(vm.searchDomainsLabel).toBe(H)
    expect(vm.timeSync.configuredServersLabel).toBe(H)
    expect(vm.timeSync.fallbackServersLabel).toBe(H)
    expect(vm.interfaces[0]?.addresses).toEqual([H])
    expect(vm.interfaces[0]?.detailLabel).toBe(H)
  })

  it('does not pair a hidden server with its address', () => {
    const both = toNetworkingSectionViewModel(
      makeHost({
        timeSync: { ...healthyTimeSync, serverName: H, serverAddress: H },
      })
    )
    expect(both.timeSync.serverLabel).toBe(H)

    const nameHidden = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, serverName: H } })
    )
    expect(nameHidden.timeSync.serverLabel).toBe(H)

    const addressHidden = toNetworkingSectionViewModel(
      makeHost({ timeSync: { ...healthyTimeSync, serverAddress: H } })
    )
    expect(addressHidden.timeSync.serverLabel).toBe('time.cloudflare.com')
  })

  it('passes a hidden hostname and gateway through for the view to dim', () => {
    const vm = toNetworkingSectionViewModel(
      makeHost({ hostname: H, defaultGateway: H })
    )
    expect(vm.hostname).toBe(H)
    expect(vm.defaultGatewayLabel).toBe(H)
  })
})
