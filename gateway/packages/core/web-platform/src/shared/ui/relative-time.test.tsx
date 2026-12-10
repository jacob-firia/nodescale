// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest'
import { act } from 'react'
import { render, screen } from '@testing-library/react'
import { RelativeTime } from './relative-time'
import { Timestamp, setCurrentTimezone } from '../lib/timestamp'

describe('RelativeTime', () => {
  beforeEach(() => {
    setCurrentTimezone('UTC')
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-04-24T14:30:00Z'))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('renders a snapshot on mount', () => {
    const ts = new Timestamp('2026-04-24T14:25:00Z')
    render(<RelativeTime ts={ts} />)
    expect(screen.getByText('5m ago')).toBeTruthy()
  })

  it('re-evaluates on the tick interval', () => {
    const ts = new Timestamp('2026-04-24T14:29:00Z')
    render(<RelativeTime ts={ts} interval={60_000} />)
    expect(screen.getByText('1m ago')).toBeTruthy()
    act(() => {
      vi.advanceTimersByTime(60_000)
    })
    expect(screen.getByText('2m ago')).toBeTruthy()
  })

  it('cleans up the timer on unmount', () => {
    const ts = new Timestamp('2026-04-24T14:29:00Z')
    const { unmount } = render(<RelativeTime ts={ts} />)
    unmount()
    // Verify no error firing after unmount
    act(() => {
      vi.advanceTimersByTime(120_000)
    })
  })
})
