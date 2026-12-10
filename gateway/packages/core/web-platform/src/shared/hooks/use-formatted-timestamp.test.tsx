// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { renderHook } from '@testing-library/react'
import { flushSync } from 'react-dom'
import { describe, it, expect, beforeEach } from 'vitest'
import { Timestamp, setCurrentTimezone } from '../lib/timestamp'
import { useTimezoneStore } from '../../app/stores/timezone-store'
import { useFormattedTimestamp } from './use-formatted-timestamp'

// A known UTC epoch: 2024-03-15T15:30:00Z
const EPOCH_MS = 1710513000000

function makeTs(epochMs: number): Timestamp {
  return new Timestamp(epochMs)
}

beforeEach(() => {
  // Reset to UTC before each test
  setCurrentTimezone('UTC')
  useTimezoneStore.getState().setTimezone('UTC', false)
})

describe('useFormattedTimestamp', () => {
  it('returns null for null timestamp', () => {
    const { result } = renderHook(() => useFormattedTimestamp(null, 'time'))
    expect(result.current).toBeNull()
  })

  it('returns null for undefined timestamp', () => {
    const { result } = renderHook(() =>
      useFormattedTimestamp(undefined, 'time')
    )
    expect(result.current).toBeNull()
  })

  it('returns formatted time string in UTC when timezone is UTC', () => {
    const ts = makeTs(EPOCH_MS)
    const { result } = renderHook(() => useFormattedTimestamp(ts, 'time'))
    // 2024-03-15T15:30:00Z in UTC
    expect(result.current).toBeTruthy()
    expect(typeof result.current).toBe('string')
  })

  it('re-renders and returns updated string when timezone changes', () => {
    const ts = makeTs(EPOCH_MS)
    const { result } = renderHook(() => useFormattedTimestamp(ts, 'time'))
    const utcValue = result.current

    flushSync(() => {
      setCurrentTimezone('America/Chicago')
      useTimezoneStore.getState().setTimezone('America/Chicago', true)
    })

    // America/Chicago is UTC-5 or UTC-6 depending on DST; value must differ from UTC
    expect(result.current).not.toBe(utcValue)
  })

  it('returns a date string for kind="date"', () => {
    const ts = makeTs(EPOCH_MS)
    const { result } = renderHook(() => useFormattedTimestamp(ts, 'date'))
    expect(result.current).toBeTruthy()
    expect(typeof result.current).toBe('string')
  })

  it('returns a datetime string for kind="datetime"', () => {
    const ts = makeTs(EPOCH_MS)
    const { result } = renderHook(() => useFormattedTimestamp(ts, 'datetime'))
    expect(result.current).toBeTruthy()
    expect(typeof result.current).toBe('string')
  })
})
