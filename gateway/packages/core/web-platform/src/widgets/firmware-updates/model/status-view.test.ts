// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import { Timestamp } from '@iot/ui/shared/lib/timestamp'

import { multicastUpdate, summary, targets } from '../test/fixtures'
import { RECENT_LIMIT, toStatusTables } from './status-view'

const at = (minute: number) =>
  new Timestamp(`2026-10-10T12:${String(minute).padStart(2, '0')}:00Z`)

describe('the Status tables', () => {
  test('a live multicast update and a live rollout are in progress, newest first', () => {
    const tables = toStatusTables(
      [summary({ rolloutId: 'r1', createdAt: at(1) })],
      multicastUpdate({ status: 'running', createdAt: at(2) }),
      targets()
    )
    expect(tables.inProgress.map(r => [r.transport, r.kind])).toEqual([
      ['MCAST', 'broadcast'],
      ['TFTP', 'rollout'],
    ])
    expect(tables.recent).toEqual([])
    expect(tables.inProgress[0]).toMatchObject({ image: 'Main SoC v1.2, App envsensor v0.3.0', nodes: '1 updated · 1 not' })
  })

  test('recent keeps the newest ten finished', () => {
    const done = Array.from({ length: 12 }, (_, i) =>
      summary({ rolloutId: `r${i}`, status: 'completed', createdAt: at(i) })
    )
    const recent = toStatusTables(done, null, targets()).recent
    expect(recent).toHaveLength(RECENT_LIMIT)
    expect(recent[0]?.id).toBe('r11')
    expect(recent[0]?.nodes).toBe('1 of 2 done')
  })
})
