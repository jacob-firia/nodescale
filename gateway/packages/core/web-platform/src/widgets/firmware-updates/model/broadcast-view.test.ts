// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'

import { campaign, mainchipTargets, targets } from '../test/fixtures'
import {
  toBroadcastSummary,
  toBucketSegments,
} from './broadcast-view'

describe('a broadcast in words', () => {
  test('names the image, the nodes and the mesh', () => {
    const s = toBroadcastSummary(campaign(), targets())
    expect(s).toMatchObject({
      title: 'Main SoC v1.0 to 3 nodes on Thread',
      heldPercent: 50,
      stagedLabel: 'Whole image on 1 of 3 nodes',
      sendingLabel: 'Pass 1 · packet 120 of 800 · 2 packets/s',
      pauseWords: null,
      guardrailWarning: null,
    })
  })

  test('a pause says why', () => {
    const s = toBroadcastSummary(
      campaign({ status: 'paused', pauseReason: 'idle_guard' }),
      targets()
    )
    expect(s.pauseWords).toMatch(/whole pass went by/)
    expect(s.sendingLabel).toBeNull()
  })

  test('suffering polls are a warning with both figures', () => {
    const s = toBroadcastSummary(
      campaign({
        guardrails: {
          baselinePollSuccess: 0.98,
          currentPollSuccess: 0.6,
          degraded: true,
          txDuration: null,
        },
      }),
      targets()
    )
    expect(s.guardrailWarning).toMatch(/60% answer now, against 98%/)
  })

  test('names another board’s chip by its served label', () => {
    const s = toBroadcastSummary(
      campaign({ processor: 'mainchip', version: '2.0' }),
      mainchipTargets()
    )
    expect(s.title).toBe('Main chip v2.0 to 3 nodes on Thread')
  })

  test('the bar leaves empty buckets out, in order', () => {
    expect(toBucketSegments(campaign().buckets).map(b => b.key)).toEqual([
      'staged',
      'mid',
      'low',
    ])
  })
})
