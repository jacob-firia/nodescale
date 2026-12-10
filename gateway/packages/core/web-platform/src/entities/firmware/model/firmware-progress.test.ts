// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, test } from 'vitest'
import {
  firmwareStatusDisplay,
  formatErrorCode,
  toProcessorDisplayStatus,
} from './firmware-progress'

describe('toProcessorDisplayStatus', () => {
  test('an application names its own steps from its progress', () => {
    const app = { processor: 'app', status: 'in_progress' }
    expect(toProcessorDisplayStatus({ ...app, progressPercent: 0 })).toBe('sent')
    expect(
      toProcessorDisplayStatus({ ...app, progressPercent: 0, targetAcked: true })
    ).toBe('acknowledged')
    expect(toProcessorDisplayStatus({ ...app, progressPercent: 20 })).toBe('downloading')
    expect(toProcessorDisplayStatus({ ...app, progressPercent: 40 })).toBe('verifying')
    expect(toProcessorDisplayStatus({ ...app, progressPercent: 60 })).toBe('installing')
    expect(toProcessorDisplayStatus({ ...app, progressPercent: 80 })).toBe('app_trial')
  })

  test('a main rejoining after its commit is not a failure', () => {
    expect(
      toProcessorDisplayStatus({
        processor: 'main',
        status: 'failed',
        progressPercent: 100,
        errorCode: 'commit_rejoin_timeout',
      })
    ).toBe('awaiting_rejoin')
    expect(
      toProcessorDisplayStatus({
        processor: 'main',
        status: 'in_progress',
        progressPercent: 100,
        isRebooting: true,
        commitSentAt: '2026-10-10T12:00:00Z',
      })
    ).toBe('awaiting_rejoin')
  })

  test('a failure with a retry scheduled is awaiting it', () => {
    expect(
      toProcessorDisplayStatus({
        processor: 'coproc',
        status: 'failed',
        progressPercent: 30,
        errorCode: 'trigger_failed',
        nextRetryAt: '2026-10-10T12:00:00Z',
      })
    ).toBe('awaiting_retry')
  })
})

describe('words', () => {
  test('a failed bundle reads as a sentence', () => {
    expect(formatErrorCode('app_trial_failed')).toBe(
      'Application failed its trial (rolled back)'
    )
    expect(formatErrorCode('node_reverted')).toBe(
      'New core never confirmed (the node put its previous core back)'
    )
    expect(formatErrorCode('awaiting_previous')).toBe(
      'Waiting: the node is fetching its previous core back'
    )
    expect(formatErrorCode('signature_refused')).toBe(
      'Signature refused (not signed by the key the node trusts)'
    )
    expect(formatErrorCode('something_new')).toBe('something_new')
    expect(formatErrorCode(null)).toBeNull()
  })

  test('every step has a label and a colour; an unknown one reads as itself', () => {
    expect(firmwareStatusDisplay('app_trial')).toEqual({
      label: 'On trial run',
      color: 'indigo',
    })
    expect(firmwareStatusDisplay('mystery')).toEqual({
      label: 'mystery',
      color: 'gray',
    })
  })
})
