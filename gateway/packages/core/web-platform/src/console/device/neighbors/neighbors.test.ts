// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  parseNeighborReport,
  toNeighborRows,
  toThreadNeighborRows,
} from './neighbors.vm'

const TWO = [
  'Neighbors: 2; dBm: rsl in/out smoothed, rssi last packet',
  '  type    MAC                      rank   etx  rslIn rslOut  rssi  life s',
  '  parent  00:00:5E:EF:10:00:00:01    256   128    -62    -60    -61     120',
  '  child   00:00:5E:EF:10:00:00:02      -     -      -      -    -70    3600',
] as const

describe('parseNeighborReport', () => {
  it('reads each neighbor, with "-" as unknown', () => {
    expect(parseNeighborReport(TWO.join('\n'))).toEqual({
      kind: 'neighbors',
      neighbors: [
        {
          type: 'parent',
          mac: '00:00:5E:EF:10:00:00:01',
          rank: 256,
          etx: 128,
          rslInDbm: -62,
          rslOutDbm: -60,
          rssiDbm: -61,
          lifetimeS: 120,
        },
        {
          type: 'child',
          mac: '00:00:5E:EF:10:00:00:02',
          rank: null,
          etx: null,
          rslInDbm: null,
          rslOutDbm: null,
          rssiDbm: -70,
          lifetimeS: 3600,
        },
      ],
    })
  })

  it("reads the firmware's CRLF line ends and a leading line break", () => {
    const report = parseNeighborReport(`\r\n${TWO.join('\r\n')}`)
    expect(report.kind).toBe('neighbors')
    expect(report.kind === 'neighbors' && report.neighbors).toHaveLength(2)
  })

  it('reads an alternate parent', () => {
    const report = parseNeighborReport(
      [
        'Neighbors: 1; dBm: rsl in/out smoothed, rssi last packet',
        TWO[1],
        '  alt     00:00:5E:EF:10:00:00:03    512   256    -80    -79    -81      60',
      ].join('\n')
    )
    expect(report).toMatchObject({
      kind: 'neighbors',
      neighbors: [{ type: 'alt', rank: 512 }],
    })
  })

  it('reads an empty table', () => {
    expect(
      parseNeighborReport(
        '\r\nNeighbors: 0; dBm: rsl in/out smoothed, rssi last packet'
      )
    ).toEqual({ kind: 'neighbors', neighbors: [] })
  })

  it('says when the node is on no network', () => {
    expect(
      parseNeighborReport('\r\nno network (net use wisun|thread)')
    ).toEqual({ kind: 'no-network' })
  })

  it('gives back the raw text when the output is not a neighbor table', () => {
    for (const raw of [
      'Unknown command: nb',
      '',
      // The count promises two rows; only one arrived.
      TWO.slice(0, 3).join('\n'),
      // A row with a column missing.
      [
        TWO[0],
        TWO[1],
        '  parent  00:00:5E:EF:10:00:00:01 256 128 -62 -60 -61',
        TWO[3],
      ].join('\n'),
      // A type the table does not know.
      [TWO[0], TWO[1], TWO[2].replace('parent', 'cousin'), TWO[3]].join('\n'),
      // No header line.
      [TWO[0], TWO[2], TWO[3]].join('\n'),
    ]) {
      expect(parseNeighborReport(raw)).toEqual({ kind: 'unparsed', raw })
    }
  })
})

describe('toNeighborRows', () => {
  it('labels the type and em-dashes what the node does not know', () => {
    const report = parseNeighborReport(TWO.join('\n'))
    if (report.kind !== 'neighbors') throw new Error('expected neighbors')
    expect(toNeighborRows(report.neighbors)).toEqual([
      {
        key: '00:00:5E:EF:10:00:00:01-0',
        type: 'Parent',
        mac: '00:00:5E:EF:10:00:00:01',
        rank: '256',
        etx: '128',
        rslIn: '-62',
        rslOut: '-60',
        rssi: '-61',
        lifetime: '120',
      },
      {
        key: '00:00:5E:EF:10:00:00:02-1',
        type: 'Child',
        mac: '00:00:5E:EF:10:00:00:02',
        rank: '—',
        etx: '—',
        rslIn: '—',
        rslOut: '—',
        rssi: '-70',
        lifetime: '3600',
      },
    ])
  })
})

// OpenThread's `neighbor table`, in the shape a node prints it (synthetic addresses).
const THREAD = [
  '| Role | RLOC16 | Age | Avg RSSI | Last RSSI | LQ In |R|D|N| Extended MAC     | Version |',
  '+------+--------+-----+----------+-----------+-------+-+-+-+------------------+---------+',
  '|   R  | 0x1400 |   1 |      -56 |       -57 |     3 |1|1|1| 0200000000000001 |       5 |',
  '|   C  | 0xE001 |  11 |      -35 |       -35 |     2 |1|1|1| 02000000000000AB |       5 |',
  '',
  'Done',
] as const

describe('parseNeighborReport on Thread', () => {
  it('reads each neighbor by its header', () => {
    expect(parseNeighborReport(THREAD.join('\r\n'))).toEqual({
      kind: 'thread-neighbors',
      neighbors: [
        {
          role: 'router',
          rloc16: '0x1400',
          ageS: 1,
          avgRssiDbm: -56,
          lastRssiDbm: -57,
          lqIn: 3,
          extAddr: '0200000000000001',
        },
        {
          role: 'child',
          rloc16: '0xe001',
          ageS: 11,
          avgRssiDbm: -35,
          lastRssiDbm: -35,
          lqIn: 2,
          extAddr: '02000000000000ab',
        },
      ],
    })
  })

  it('reads a table without LQ In, as older OpenThread prints', () => {
    const old = [
      '| Role | RLOC16 | Age | Avg RSSI | Last RSSI |R|D|N| Extended MAC     |',
      '+------+--------+-----+----------+-----------+-+-+-+------------------+',
      '|   R  | 0x1400 |   1 |      -56 |       -57 |1|1|1| 0200000000000001 |',
      'Done',
    ].join('\n')
    expect(parseNeighborReport(old)).toMatchObject({
      kind: 'thread-neighbors',
      neighbors: [{ rloc16: '0x1400', lqIn: null }],
    })
  })

  it('reads an empty table', () => {
    expect(
      parseNeighborReport([THREAD[0], THREAD[1], '', 'Done'].join('\r\n'))
    ).toEqual({ kind: 'thread-neighbors', neighbors: [] })
  })

  it('gives back the raw text when a row does not parse', () => {
    for (const raw of [
      [THREAD[0], THREAD[1], THREAD[2].replace('0x1400', 'nope')].join('\n'),
      [THREAD[0], THREAD[1], '|   R  | 0x1400 |   1 |'].join('\n'),
      // The header lost a column the table needs.
      [THREAD[0].replace('Avg RSSI', 'Average'), THREAD[1], THREAD[2]].join(
        '\n'
      ),
    ]) {
      expect(parseNeighborReport(raw)).toEqual({ kind: 'unparsed', raw })
    }
  })
})

describe('toThreadNeighborRows', () => {
  it('labels the role', () => {
    const report = parseNeighborReport(THREAD.join('\n'))
    if (report.kind !== 'thread-neighbors') throw new Error('expected thread')
    expect(toThreadNeighborRows(report.neighbors)[1]).toEqual({
      key: '02000000000000ab-1',
      role: 'Child',
      rloc16: '0xe001',
      extAddr: '02000000000000ab',
      avgRssi: '-35',
      lastRssi: '-35',
      lqIn: '2',
      age: '11',
    })
  })
})
