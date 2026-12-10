// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'

import { device, rollout, step, summary, targets } from '../test/fixtures'
import {
  rolloutActions,
  rolloutStatus,
  toDeviceRows,
  toRolloutCard,
} from './rollout-view'

describe('a rollout in words', () => {
  test('a hold says so instead of "active"', () => {
    expect(rolloutStatus(summary({ awaitingApproval: true }))).toEqual({
      label: 'Waiting for approval',
      color: 'yellow',
    })
  })

  test('done with failures is not plain done', () => {
    expect(
      rolloutStatus(summary({ status: 'completed', hadFailures: true })).label
    ).toBe('Done, with failures')
  })

  test('the card names what was sent and how far it got', () => {
    expect(toRolloutCard(summary({ devicesFailed: 1 }), targets())).toMatchObject({
      title: 'Main SoC v1.0',
      live: true,
      progress: 50,
      countsLabel: '1 of 2 nodes done · 1 failed',
    })
  })
})

describe('the node rows', () => {
  test('a failed bundle reads as a sentence, failures first', () => {
    const rows = toDeviceRows(
      [
        device({
          nodeId: 'ok',
          name: 'A',
          overallStatus: 'completed',
          overallProgress: 100,
          processors: [
            step({
              processor: 'app',
              status: 'completed',
              targetVersion: 'envsensor@0.3.0',
              fromVersion: 'envsensor@0.2.0',
              progressPercent: 100,
            }),
          ],
        }),
        device({
          nodeId: 'bad',
          name: 'B',
          overallStatus: 'failed',
          processors: [
            step({
              processor: 'app',
              status: 'failed',
              targetVersion: 'envsensor@0.4.0',
              fromVersion: 'envsensor@0.3.0',
              errorCode: 'app_trial_failed',
              errorMessage: 'ready() not called within 30 s',
            }),
          ],
        }),
      ],
      rollout(),
      targets()
    )
    expect(rows.map(r => r.id)).toEqual(['bad', 'ok'])
    expect(rows[0]?.steps[0]).toMatchObject({
      processorLabel: 'App',
      change: 'envsensor 0.3.0 → envsensor 0.4.0',
      error: 'Application failed its trial (rolled back)',
      errorDetail: 'ready() not called within 30 s',
    })
    expect(rows[1]?.steps[0]?.status.label).toBe('Completed')
  })

  test('only the rollout’s targets show', () => {
    const [row] = toDeviceRows(
      [
        device({
          nodeId: 'n',
          processors: [step({ processor: 'main' }), step({ processor: 'app', targetVersion: 'envsensor@0.3.0', progressPercent: 80 })],
        }),
      ],
      rollout(),
      targets()
    )
    expect(row?.steps.map(s => s.processor)).toEqual(['app'])
    expect(row?.steps[0]?.status.label).toBe('On trial run')
  })

  test('a retry shows its attempt', () => {
    const [row] = toDeviceRows(
      [device({ nodeId: 'n', processors: [step({ processor: 'app', retryCount: 1 })] })],
      rollout(),
      targets()
    )
    expect(row?.steps[0]?.attempt).toBe('Retried once')
  })
})

describe('what can be done', () => {
  test('a live rollout pauses and cancels; failures retry', () => {
    expect(rolloutActions(rollout({ status: 'active' }))).toEqual({
      canPause: true,
      canResume: false,
      canCancel: true,
      canRetryFailed: true,
      canSendAgain: false,
      canApprove: false,
    })
  })

  test('a finished rollout’s failures are sent again, not retried', () => {
    expect(rolloutActions(rollout({ status: 'failed' }))).toMatchObject({
      canRetryFailed: false,
      canSendAgain: true,
      canCancel: false,
    })
  })

  test('a hold is approved, not paused', () => {
    expect(
      rolloutActions(rollout({ awaitingApproval: true, devicesFailed: 0 }))
    ).toMatchObject({ canPause: false, canApprove: true, canRetryFailed: false })
  })
})
