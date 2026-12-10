// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import {
  toActiveRolloutsKpi,
  toAlarmsKpi,
  toDevicesOnlineKpi,
  toTagsPresentKpi,
} from './fleet-kpis.vm'
import {
  isActiveRolloutStatus,
  toFirmwareRolloutViewModel,
} from './firmware-rollout.vm'
import { formatUptime, toGatewayInfoViewModel } from './gateway-info.vm'
import { toSystemHealthViewModel } from './system-health.vm'
import { toLanRows, toNetworkStatusViewModel } from './network-status.vm'
import { toTagPresenceViewModel } from './tag-presence.vm'

describe('toAlarmsKpi', () => {
  it('reports all-clear when there are no active alarms', () => {
    const vm = toAlarmsKpi({ activeUnacknowledged: 0, activeAcknowledged: 0 })
    expect(vm.value).toBe('0')
    expect(vm.tone).toBe('normal')
    expect(vm.description).toBe('All clear')
  })

  it('is critical while any alarm is unacknowledged', () => {
    const vm = toAlarmsKpi({ activeUnacknowledged: 2, activeAcknowledged: 1 })
    expect(vm.value).toBe('3')
    expect(vm.tone).toBe('critical')
    expect(vm.description).toBe('2 unacknowledged')
  })

  it('is warning when all active alarms are acknowledged', () => {
    const vm = toAlarmsKpi({ activeUnacknowledged: 0, activeAcknowledged: 2 })
    expect(vm.value).toBe('2')
    expect(vm.tone).toBe('warning')
    expect(vm.description).toBe('2 acknowledged')
  })

  it('is neutral-safe when counts are unavailable', () => {
    expect(toAlarmsKpi(undefined).value).toBe('0')
  })
})

describe('toDevicesOnlineKpi', () => {
  it('is neutral with no devices', () => {
    const vm = toDevicesOnlineKpi([])
    expect(vm.value).toBe('—')
    expect(vm.tone).toBe('neutral')
    expect(vm.description).toBe('No devices registered')
  })

  it('warns on partial connectivity and averages reported SoC', () => {
    const vm = toDevicesOnlineKpi([
      { isOnline: true, batterySoc: 80 },
      { isOnline: true, batterySoc: 60 },
      { isOnline: false, batterySoc: null },
    ])
    expect(vm.value).toBe('2 / 3')
    expect(vm.tone).toBe('warning')
    expect(vm.description).toBe('Avg battery 70%')
  })

  it('is critical when the whole fleet is offline', () => {
    const vm = toDevicesOnlineKpi([
      { isOnline: false, batterySoc: null },
      { isOnline: false, batterySoc: null },
    ])
    expect(vm.value).toBe('0 / 2')
    expect(vm.tone).toBe('critical')
    expect(vm.description).toBe('2 offline')
  })

  it('links to the devices still in setup while every device is online', () => {
    const vm = toDevicesOnlineKpi([
      { isOnline: true, batterySoc: null, nodeStatus: 'pending' },
      { isOnline: true, batterySoc: null, nodeStatus: 'pending' },
      { isOnline: true, batterySoc: null, nodeStatus: 'normal' },
    ])
    expect(vm.value).toBe('3 / 3')
    expect(vm.tone).toBe('normal')
    expect(vm.description).toBe('2 in setup')
    expect(vm.descriptionTo).toBe('/devices?status=pending')
  })

  it('says what is offline before what is in setup', () => {
    const vm = toDevicesOnlineKpi([
      { isOnline: true, batterySoc: null, nodeStatus: 'pending' },
      { isOnline: false, batterySoc: null, nodeStatus: 'offline' },
    ])
    expect(vm.description).toBe('1 offline')
    expect(vm.descriptionTo).toBeUndefined()
  })

  it('has no link when no device is in setup', () => {
    const vm = toDevicesOnlineKpi([
      { isOnline: true, batterySoc: null, nodeStatus: 'normal' },
    ])
    expect(vm.description).toBe('0 offline')
    expect(vm.descriptionTo).toBeUndefined()
  })
})

describe('toTagsPresentKpi', () => {
  it('counts live + recent as present', () => {
    const vm = toTagsPresentKpi([
      { freshness: 'live' },
      { freshness: 'recent' },
      { freshness: 'stale' },
    ])
    expect(vm.value).toBe('2')
    expect(vm.description).toBe('3 tracked')
  })

  it('is neutral with no tags', () => {
    const vm = toTagsPresentKpi([])
    expect(vm.value).toBe('0')
    expect(vm.tone).toBe('neutral')
    expect(vm.description).toBe('No tags tracked')
  })
})

describe('toActiveRolloutsKpi', () => {
  it('counts only in-flight rollouts and flags failures', () => {
    const vm = toActiveRolloutsKpi([
      { status: 'in_progress', hadFailures: true },
      { status: 'completed', hadFailures: false },
    ])
    expect(vm.value).toBe('1')
    expect(vm.tone).toBe('warning')
    expect(vm.description).toBe('Failures detected')
  })

  it('is neutral when nothing is in progress', () => {
    const vm = toActiveRolloutsKpi([
      { status: 'completed', hadFailures: false },
    ])
    expect(vm.value).toBe('0')
    expect(vm.tone).toBe('neutral')
    expect(vm.description).toBe('None in progress')
  })
})

describe('isActiveRolloutStatus', () => {
  it('treats non-terminal statuses as active', () => {
    expect(isActiveRolloutStatus('in_progress')).toBe(true)
    expect(isActiveRolloutStatus('active')).toBe(true)
    expect(isActiveRolloutStatus('Completed')).toBe(false)
    expect(isActiveRolloutStatus('failed')).toBe(false)
    expect(isActiveRolloutStatus('cancelled')).toBe(false)
  })
})

function rollout(
  over: Partial<Parameters<typeof toFirmwareRolloutViewModel>[0][number]> = {}
) {
  return {
    rolloutId: 'r1',
    status: 'in_progress',
    hadFailures: false,
    devicesFailed: 0,
    devicesCompleted: 2,
    totalDevices: 7,
    currentStage: 1,
    totalStages: 3,
    overallProgress: 45.6,
    firmwareTargets: { main: '0.3', coproc: '0.2' },
    ...over,
  }
}

describe('toFirmwareRolloutViewModel', () => {
  it('is empty with no rollouts', () => {
    const vm = toFirmwareRolloutViewModel([])
    expect(vm.isEmpty).toBe(true)
    expect(vm.activeCount).toBe(0)
    expect(vm.summaryLabel).toBeNull()
    expect(vm.rows).toHaveLength(0)
  })

  it('renders a rollout row with humanized status, progress and targets', () => {
    const vm = toFirmwareRolloutViewModel([
      rollout({ hadFailures: true, devicesFailed: 1 }),
    ])
    const [row] = vm.rows
    expect(vm.activeCount).toBe(1)
    expect(vm.summaryLabel).toBe('1 in progress')
    expect(row!.statusLabel).toBe('In Progress')
    expect(row!.tone).toBe('warning')
    expect(row!.progressPct).toBe(46)
    expect(row!.devicesLabel).toBe('2/7 devices')
    expect(row!.stageLabel).toBe('Stage 2 of 3')
    expect(row!.targetsLabel).toBe('main → 0.3 · coproc → 0.2')
    expect(row!.failuresLabel).toBe('1 failed')
  })

  it('orders active rollouts ahead of settled ones and caps the list', () => {
    const vm = toFirmwareRolloutViewModel([
      rollout({ rolloutId: 'done', status: 'completed' }),
      rollout({ rolloutId: 'live', status: 'in_progress' }),
      rollout({ rolloutId: 'a', status: 'active' }),
      rollout({ rolloutId: 'b', status: 'active' }),
    ])
    expect(vm.rows).toHaveLength(3)
    expect(vm.rows[0]!.active).toBe(true)
    expect(vm.rows.map(r => r.id)).not.toContain('done')
  })
})

describe('formatUptime', () => {
  it('formats spans and guards bad input', () => {
    expect(formatUptime(null)).toBe('—')
    expect(formatUptime(-5)).toBe('—')
    expect(formatUptime(30)).toBe('<1m')
    expect(formatUptime(120)).toBe('2m')
    expect(formatUptime(3661)).toBe('1h 1m')
    expect(formatUptime(90_000)).toBe('1d 1h')
  })
})

describe('toGatewayInfoViewModel', () => {
  it('defaults gracefully when nothing is available', () => {
    const vm = toGatewayInfoViewModel(undefined, undefined)
    expect(vm.siteName).toBe('Demo site')
    expect(vm.rows).toHaveLength(0)
  })

  it('composes identity rows from status + version', () => {
    const vm = toGatewayInfoViewModel(
      {
        uptime: 3661,
        timeZone: 'UTC',
        lat: 33.1,
        lng: -112.2,
        siteName: 'Yard',
      },
      { version: '0.1.8' },
      '  Gate code 1234  '
    )
    expect(vm.siteName).toBe('Yard')
    expect(vm.notes).toBe('Gate code 1234')
    const byLabel = Object.fromEntries(vm.rows.map(r => [r.label, r.value]))
    expect('Gateway ID' in byLabel).toBe(false)
    expect(byLabel['Version']).toBe('v0.1.8')
    expect(byLabel['Uptime']).toBe('1h 1m')
    expect(byLabel['Location']).toBe('33.1000, -112.2000')
  })

  it('omits the version row when version is unavailable', () => {
    const vm = toGatewayInfoViewModel(
      {
        uptime: 10,
        timeZone: 'UTC',
        lat: 0,
        lng: 0,
        siteName: '',
      },
      undefined
    )
    expect(vm.rows.some(r => r.label === 'Version')).toBe(false)
    expect(vm.notes).toBeNull()
  })
})

function meshStatus(overrides: Record<string, unknown> = {}) {
  return {
    radio: 'subghz',
    protocol: 'wisun',
    state: 'up',
    pollSuccessRatePct: 98,
    registeredNodeCount: 7,
    onlineNodeCount: 6,
    cyclePeriod: 31.4,
    expectedDownCount: 0,
    ...overrides,
  } as Parameters<typeof toSystemHealthViewModel>[0] extends infer S
    ? S extends { meshes: (infer M)[] }
      ? M
      : never
    : never
}

describe('toSystemHealthViewModel', () => {
  it('has no data without a status', () => {
    const vm = toSystemHealthViewModel(undefined)
    expect(vm.hasData).toBe(false)
    expect(vm.meshes).toEqual([])
  })

  it('derives health, metrics and rows from the mesh', () => {
    const vm = toSystemHealthViewModel({ meshes: [meshStatus()] })
    const [mesh] = vm.meshes
    expect(mesh!.title).toBeNull()
    expect(mesh!.overallLabel).toBe('Up')
    expect(mesh!.overallTone).toBe('normal')
    const poll = mesh!.metrics.find(m => m.label === 'Poll success')
    const nodes = mesh!.metrics.find(m => m.label === 'Nodes online')
    expect(poll!.value).toBe(98)
    expect(poll!.tone).toBe('normal')
    expect(nodes!.value).toBe(86) // round(6/7*100)
    expect(nodes!.tone).toBe('warning')
    const rows = Object.fromEntries(mesh!.rows.map(r => [r.label, r.value]))
    expect(rows['Poll cycle']).toBe('31s')
    expect(rows['Nodes']).toBe('6 of 7')
    expect('Expected down' in rows).toBe(false)
  })

  it('surfaces an expected-down row and maps a faulted border router to Down', () => {
    const vm = toSystemHealthViewModel({
      meshes: [meshStatus({ state: 'faulted', expectedDownCount: 2 })],
    })
    const [mesh] = vm.meshes
    expect(mesh!.overallLabel).toBe('Down')
    expect(mesh!.overallTone).toBe('critical')
    const rows = Object.fromEntries(mesh!.rows.map(r => [r.label, r.value]))
    expect(rows['Expected down']).toBe('2 devices')
  })

  it('shows each running mesh by itself, named, and not a radio that is off', () => {
    const vm = toSystemHealthViewModel({
      meshes: [
        meshStatus(),
        meshStatus({
          radio: '2p4ghz',
          protocol: 'thread',
          state: 'stalled',
          onlineNodeCount: 0,
        }),
        meshStatus({ radio: 'spare', protocol: null, state: 'disabled' }),
      ],
    })
    expect(vm.meshes.map(m => [m.title, m.overallLabel])).toEqual([
      ['Wi-SUN', 'Up'],
      ['Thread', 'Up'],
    ])
  })
})

describe('toNetworkStatusViewModel', () => {
  it('has no chips and no data without a status', () => {
    const vm = toNetworkStatusViewModel(undefined)
    expect(vm.hasData).toBe(false)
    expect(vm.services).toEqual([])
  })

  it('leaves the mesh service out: the Mesh Network card already says it', () => {
    const vm = toNetworkStatusViewModel({ mesh: 'active' })
    expect(vm.hasData).toBe(true)
    expect(vm.services).toEqual([])
  })

  it('lists each radio with its mesh state', () => {
    const vm = toNetworkStatusViewModel({ mesh: 'online' }, [
      { radio: 'subghz', protocol: 'wisun', state: 'up' },
      { radio: '2p4ghz', protocol: null, state: 'disabled' },
    ])
    expect(vm.services.map(s => [s.label, s.statusLabel, s.tone])).toEqual([
      ['Wi-SUN', 'Up', 'normal'],
      ['2.4 GHz radio', 'Off', 'neutral'],
    ])
  })
})

describe('toLanRows', () => {
  const iface = {
    mac: null,
    mtu: 1500,
    ipv6Addresses: [],
  }

  it('names the link that carries the default route, and its address', () => {
    const rows = toLanRows({
      hostname: 'gw-lab-1',
      defaultGateway: '192.168.1.1',
      interfaces: [
        {
          ...iface,
          name: 'docker0',
          isUp: false,
          ipv4Addresses: ['172.17.0.1/16'],
          carriesDefaultRoute: false,
        },
        {
          ...iface,
          name: 'wlan0',
          isUp: true,
          ipv4Addresses: ['192.168.1.20/24'],
          carriesDefaultRoute: true,
        },
      ],
    })
    expect(rows.map(r => [r.label, r.value])).toEqual([
      ['Hostname', 'gw-lab-1'],
      ['Link', 'Wi-Fi (wlan0)'],
      ['IP address', '192.168.1.20'],
      ['Router', '192.168.1.1'],
    ])
  })

  it('says so when no link carries a default route', () => {
    const rows = toLanRows({
      hostname: 'h',
      defaultGateway: null,
      interfaces: [],
    })
    expect(rows.map(r => r.value)).toEqual(['h', 'No default route'])
  })

  it('is empty without the host report', () => {
    expect(toLanRows(undefined)).toEqual([])
  })
})

describe('toTagPresenceViewModel', () => {
  it('is empty with no tags', () => {
    const vm = toTagPresenceViewModel([], [])
    expect(vm.isEmpty).toBe(true)
    expect(vm.summaryLabel).toBe('No tags tracked')
  })

  it('ranks present tags first and resolves type names', () => {
    const vm = toTagPresenceViewModel(
      [
        {
          freshness: 'lost',
          commissionedType: 'inspection',
          label: null,
          mac: 'AA:BB:CC:DD:EE:FF',
          observingNodeCount: 1,
        },
        {
          freshness: 'live',
          commissionedType: null,
          label: 'Sprayer',
          mac: '11:22:33:44:55:66',
          observingNodeCount: 3,
        },
      ],
      [{ id: 'inspection', displayName: 'Inspection Crew' }]
    )
    expect(vm.presentCount).toBe(1)
    expect(vm.totalCount).toBe(2)
    expect(vm.summaryLabel).toBe('1 of 2 present')
    // live sorts ahead of lost
    expect(vm.rows[0]!.name).toBe('Sprayer')
    expect(vm.rows[0]!.freshnessLabel).toBe('Live')
    expect(vm.rows[0]!.observedByLabel).toBe('3 nodes')
    // label-less tag falls back to its resolved type name
    expect(vm.rows[1]!.name).toBe('Inspection Crew')
    expect(vm.rows[1]!.freshnessLabel).toBe('Lost')
    expect(vm.rows[1]!.observedByLabel).toBe('1 node')
  })

  type Tag = Parameters<typeof toTagPresenceViewModel>[0][number]
  const tag = (label: string): Tag => ({
    freshness: 'live',
    commissionedType: null,
    label,
    mac: label,
    observingNodeCount: 1,
  })

  it('orders present tags by name, the same way on every load', () => {
    const names = ['Pallet Jack 2', 'Forklift 10', 'Cooler Cart', 'Forklift 2']
    const once = toTagPresenceViewModel(
      names.map(n => tag(n)),
      []
    )
    const again = toTagPresenceViewModel(
      [...names].reverse().map(n => tag(n)),
      []
    )
    const order = ['Cooler Cart', 'Forklift 2', 'Forklift 10', 'Pallet Jack 2']
    expect(once.rows.map(r => r.name)).toEqual(order)
    expect(again.rows.map(r => r.name)).toEqual(order)
  })

  it('lists every tag up to six, and says "6 of 6 present" over all six', () => {
    const vm = toTagPresenceViewModel(
      ['A', 'B', 'C', 'D', 'E', 'F'].map(n => tag(n)),
      []
    )
    expect(vm.summaryLabel).toBe('6 of 6 present')
    expect(vm.rows).toHaveLength(6)
    expect(vm.moreCount).toBe(0)
  })

  it('over six, lists five and counts the rest', () => {
    const vm = toTagPresenceViewModel(
      ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'].map(n => tag(n)),
      []
    )
    expect(vm.rows.map(r => r.name)).toEqual(['A', 'B', 'C', 'D', 'E'])
    expect(vm.moreCount).toBe(3)
  })
})
