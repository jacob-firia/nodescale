// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'

import { ENV_NODE, PUMP_NODE, candidate, mainchipTargets, node, targets } from '../test/fixtures'
import {
  NO_FILTER,
  bestBroadcastMesh,
  distinctOf,
  filterRows,
  pageOf,
  broadcastAvailability,
  defaultMethod,
  describeSteps,
  preselectedIds,
  selectedOffered,
  toBroadcastNodeRows,
  toBroadcastRequest,
  toDirectNodeRows,
  toFirmwareTargets,
  toRolloutRequest,
  toUpdateTargets,
} from './update-plan'

const SERVED = targets()
const IMAGE = { main: '1.0' }
const BUNDLE = { app: 'envsensor@0.3.0' }

describe('how an update is sent', () => {
  test('one image broadcasts by default', () => {
    expect(broadcastAvailability(IMAGE, SERVED)).toEqual({ available: true, processors: ['main'] })
    expect(defaultMethod(IMAGE)).toBe('broadcast')
  })

  test('any mix broadcasts by default too', () => {
    const all = { main: '1.0', coproc: '0.5', app: 'envsensor@0.3.0' }
    expect(broadcastAvailability(all, SERVED)).toEqual({ available: true, processors: ['main', 'coproc', 'app'] })
    expect(defaultMethod(all)).toBe('broadcast')
    expect(defaultMethod({ ...IMAGE, app: 'envsensor@0.3.0' })).toBe('broadcast')
  })

  test('a broadcast names its kinds in the order they are sent', () => {
    expect(describeSteps({ main: '1.3', coproc: '0.6', app: 'envsensor@0.3.3' }, SERVED)).toBe(
      'Coprocessor v0.6, Main SoC v1.3, App envsensor v0.3.3'
    )
  })

  test('another board’s kinds are named and ordered by its own served list', () => {
    const served = mainchipTargets()
    const chosen = { app: 'envsensor@0.3.3', mainchip: '2.0' }
    expect(describeSteps(chosen, served)).toBe('Main chip v2.0, App envsensor v0.3.3')
    expect(broadcastAvailability(chosen, served)).toEqual({ available: true, processors: ['mainchip', 'app'] })
    const [row] = toDirectNodeRows(
      [node({ id: 'n', firmwareVersions: { mainchip: 1.5 } })],
      { mainchip: '2.0' },
      served
    )
    expect(row?.versionsLabel).toBe('Main chip 1.5')
  })

  test('nothing chosen is nothing to broadcast, and says so', () => {
    const none = broadcastAvailability({}, SERVED)
    expect(none.available ? '' : none.reason).toMatch(/Choose a firmware image or an application/)
  })
})

describe('the nodes a direct update offers', () => {
  test('an application is offered only to nodes with the app set', () => {
    const rows = toDirectNodeRows([PUMP_NODE, ENV_NODE], BUNDLE, SERVED)
    const byId = new Map(rows.map(r => [r.id, r]))
    expect(byId.get('wp2')).toMatchObject({
      selectable: true,
      preselected: true,
      versionsLabel: 'envsensor 0.2.0',
    })
    expect(byId.get('wp1')).toMatchObject({
      selectable: false,
      preselected: false,
      note: 'Runs no applications',
    })
  })

  test('a node already on the version is offered but not ticked', () => {
    const rows = toDirectNodeRows([ENV_NODE], { ...IMAGE }, SERVED)
    expect(rows[0]).toMatchObject({
      selectable: true,
      preselected: false,
      note: 'Already up to date',
      versionsLabel: 'Main SoC 1.0',
    })
  })

  test('a node not read yet is offered, and the gateway judges it later', () => {
    const fresh = node({ id: 'n', featureSets: [], firmwareVersions: { main: null, coproc: null } })
    const [row] = toDirectNodeRows([fresh], BUNDLE, SERVED)
    expect(row).toMatchObject({ selectable: true, preselected: true })
    expect(row?.note).toMatch(/Not read yet/)
  })

  test('rows run by name, numbers in order', () => {
    const rows = toDirectNodeRows(
      [node({ id: 'b', name: 'Node 10' }), node({ id: 'a', name: 'Node 9' })],
      IMAGE,
      SERVED
    )
    expect(rows.map(r => r.name)).toEqual(['Node 9', 'Node 10'])
  })
})

describe('the nodes a broadcast offers', () => {
  test('eligible nodes are ticked; others show the gateway’s reason', () => {
    const rows = toBroadcastNodeRows(
      [
        candidate({ nodeId: 'a' }),
        candidate({
          nodeId: 'b',
          eligible: false,
          selectable: false,
          meshId: 'subghz',
          reason: 'on the subghz mesh',
        }),
        candidate({
          nodeId: 'c',
          eligible: false,
          reason: 'Main 0.2 has no multicast receiver (needs 0.3+)',
        }),
      ],
      ['main'],
      '2p4ghz',
      id => (id === 'subghz' ? 'Wi-SUN' : 'Thread'),
      SERVED
    )
    expect(preselectedIds(rows)).toEqual(new Set(['a']))
    expect(rows[1]).toMatchObject({ selectable: false, note: 'On the Wi-SUN mesh' })
    expect(rows[2]).toMatchObject({
      selectable: true,
      preselected: false,
      note: 'Main 0.2 has no multicast receiver (needs 0.3+)',
    })
    expect(rows[0]?.versionsLabel).toBe('Main SoC 0.9')
  })

  test('an application broadcast shows what each node runs, by application', () => {
    const rows = toBroadcastNodeRows(
      [
        candidate({ nodeId: 'a', appCur: 'envsensor@0.2.0' }),
        candidate({ nodeId: 'b', eligible: false, appCur: 'crash@0.1.0', reason: 'runs crash@0.1.0' }),
        candidate({ nodeId: 'c', eligible: false, appCur: null, reason: 'runs no application' }),
      ],
      ['app'],
      '2p4ghz',
      () => 'Thread',
      SERVED
    )
    expect(preselectedIds(rows)).toEqual(new Set(['a']))
    expect(rows.map(r => r.versionsLabel)).toEqual(['envsensor 0.2.0', 'crash 0.1.0', 'no app'])
    expect(rows[1]).toMatchObject({ selectable: true, note: 'runs crash@0.1.0' })
  })

  test('an update of several kinds shows each one the node runs', () => {
    const rows = toBroadcastNodeRows(
      [candidate({ nodeId: 'a', appCur: 'envsensor@0.2.0' })],
      ['main', 'app'],
      '2p4ghz',
      () => 'Thread',
      SERVED
    )
    expect(rows[0]?.versionsLabel).toBe('Main SoC 0.9 · envsensor 0.2.0')
  })

  test('a ticked node that stops being offered is not sent', () => {
    const rows = toBroadcastNodeRows(
      [candidate({ nodeId: 'a', selectable: false })],
      ['main'],
      '2p4ghz',
      () => 'Thread',
      SERVED
    )
    expect(selectedOffered(rows, new Set(['a']))).toEqual([])
  })
})

describe('the mesh a broadcast opens on', () => {
  const answer = (eligible: number) => ({
    items: Array.from({ length: eligible }, (_, i) =>
      candidate({ nodeId: `n${i}` })
    ),
  })

  test('the one with the eligible nodes, not the gateway’s default', () => {
    const byMesh = new Map([
      ['subghz', answer(0)],
      ['2p4ghz', answer(1)],
    ])
    expect(bestBroadcastMesh(byMesh, 'subghz')).toBe('2p4ghz')
  })

  test('the gateway’s default on a tie, or before any answer', () => {
    const byMesh = new Map([
      ['subghz', answer(1)],
      ['2p4ghz', answer(1)],
    ])
    expect(bestBroadcastMesh(byMesh, 'subghz')).toBe('subghz')
    expect(bestBroadcastMesh(new Map(), 'subghz')).toBe('subghz')
  })
})

describe('the requests', () => {
  test('a multicast update carries every kind chosen, on one mesh, at the gateway’s own pace', () => {
    expect(toBroadcastRequest({ ...IMAGE, app: 'envsensor@0.3.0' }, ['wp2'], '2p4ghz')).toEqual({
      targets: { main: '1.0', app: 'envsensor@0.3.0' },
      nodeIds: ['wp2'],
      mesh: '2p4ghz',
    })
  })

  test('a send-again starts from the targets the update carried', () => {
    expect(toUpdateTargets({ app: 'envsensor@0.3.0' })).toEqual(BUNDLE)
  })

  test('a rollout goes to every node at once, no approval gates, at the gateway’s own pace', () => {
    expect(toRolloutRequest(toFirmwareTargets(BUNDLE), ['wp2'])).toEqual({
      nodeIds: ['wp2'],
      firmwareTargets: { app: 'envsensor@0.3.0' },
      stagePercentages: [100],
      autoAdvanceStages: true,
    })
  })
})

describe('the target table', () => {
  const rows = toDirectNodeRows(
    [
      PUMP_NODE,
      ENV_NODE,
      node({ id: 'wp3', name: 'Env 2', online: false, mesh: 'subghz' }),
      node({ id: 'wp4', name: 'Env 3', mesh: null }),
    ],
    IMAGE,
    SERVED
  )
  const names = (filter = NO_FILTER) => filterRows(rows, filter).map(r => r.name)

  test('filters by mesh, keeping nodes whose mesh is not known yet', () => {
    expect(names({ ...NO_FILTER, mesh: 'subghz' })).toEqual(['Env 2', 'Env 3'])
  })

  test('filters by online state and kind', () => {
    expect(names({ ...NO_FILTER, online: 'offline' })).toEqual(['Env 2'])
    expect(names({ ...NO_FILTER, kind: 'pump' })).toEqual(['Row 7'])
    expect(distinctOf(rows, 'kind')).toEqual(['env_sensor', 'pump'])
    expect(distinctOf(rows, 'mesh')).toEqual(['2p4ghz', 'subghz'])
  })

  test('pages, clamping a page past the end', () => {
    const page = pageOf([1, 2, 3, 4, 5], 9, 2)
    expect(page).toEqual({ items: [5], page: 3, totalPages: 3, rangeLabel: '5–5 of 5' })
    expect(pageOf([], 1, 25).rangeLabel).toBe('0 of 0')
  })
})
