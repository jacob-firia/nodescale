// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { READER, record, response } from '../test/fixtures'
import {
  formatUptimeMs,
  toDeviceLogFooter,
  toDeviceLogRows,
  toDeviceLogViewModel,
} from './device-log.view'

describe('formatUptimeMs', () => {
  it('shows the two largest units', () => {
    expect(formatUptimeMs(723_000)).toBe('12m 3s')
    expect(formatUptimeMs(45_400)).toBe('45s')
    expect(formatUptimeMs(2 * 3_600_000 + 5 * 60_000)).toBe('2h 5m')
    expect(formatUptimeMs(3 * 86_400_000 + 4 * 3_600_000)).toBe('3d 4h')
  })
})

describe('toDeviceLogRows', () => {
  it('shows the node time when the gateway saw the boot, else the uptime', () => {
    const [seen, unseen] = toDeviceLogRows([
      record(),
      record({ seq: 40, time: null }),
    ])
    expect(seen).toMatchObject({ kind: 'record', key: '7:41' })
    expect(seen?.kind === 'record' && seen.when).not.toContain('uptime')
    expect(unseen).toMatchObject({ kind: 'record', when: 'uptime 12m 3s' })
  })

  it('puts a lost marker below the record the gap precedes', () => {
    const rows = toDeviceLogRows([
      record({ seq: 50, lostBefore: 3 }),
      record({ seq: 46, lostBefore: 1 }),
    ])
    expect(rows.map(r => (r.kind === 'lost' ? r.label : r.key))).toEqual([
      '7:50',
      '3 records lost',
      '7:46',
      '1 record lost',
    ])
  })

  it('keeps an undecoded record as its token and arguments', () => {
    const [row] = toDeviceLogRows([
      record({ text: null, token: 'deadbeef', argsHex: '0102ff' }),
    ])
    expect(row).toMatchObject({ text: null, raw: 'deadbeef 0102ff' })
  })

  it('colours levels worst first, and an unknown one grey', () => {
    const rows = toDeviceLogRows([
      record({ seq: 3, level: 'CRITICAL' }),
      record({ seq: 2, level: 'ERROR' }),
      record({ seq: 1, level: 'NOTICE' }),
    ])
    expect(rows.map(r => r.kind === 'record' && r.levelColor)).toEqual([
      'red',
      'orange',
      'gray',
    ])
  })
})

describe('toDeviceLogFooter', () => {
  // 12 s after 10:34:20 UTC. The console shows times in UTC until the gateway
  // names a time zone, so the expected text holds on any machine.
  const NOW = Date.UTC(2026, 10, 16, 10, 34, 32)

  it('says when the reader last checked and how often it failed, with the counts on hover', () => {
    expect(toDeviceLogFooter(READER, 142, NOW)).toEqual({
      line: 'Last checked Nov 16, 2026, 10:34:20 AM · 1 failed',
      detail: '4 reads · 1 failed · 142 formats',
    })
  })

  it('leaves out failures when there are none', () => {
    expect(
      toDeviceLogFooter(
        { ...READER, lastCheckAgoSec: null, lgets: 1, lgetFailures: 0 },
        1,
        NOW
      )
    ).toEqual({
      line: 'Not checked yet',
      detail: '1 read · 0 failed · 1 format',
    })
  })

  it('says so when the gateway has no reader', () => {
    expect(toDeviceLogFooter(null, 0, NOW)).toEqual({
      line: 'The gateway is not reading node logs',
      detail: '0 formats',
    })
  })
})

describe('toDeviceLogViewModel', () => {
  it('is empty when the node has sent nothing', () => {
    expect(toDeviceLogViewModel(response([])).isEmpty).toBe(true)
  })
})
