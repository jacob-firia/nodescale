// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { render, screen } from '@testing-library/react'
import { flushSync } from 'react-dom'
import { describe, it, expect, beforeEach } from 'vitest'
import { Timestamp, setCurrentTimezone } from '../../../shared/lib/timestamp'
import { useTimezoneStore } from '../../../app/stores/timezone-store'

// A fixed UTC epoch: 2024-03-15T10:00:00Z
// In UTC:              10:00 AM
// In America/Chicago:  05:00 AM (CDT, UTC-5)
const EPOCH_MS = 1710496800000

/** Minimal Pattern B component: subscription at top, .format() inside map() */
function PatternBComponent({ items }: { items: Timestamp[] }) {
  // Pattern B subscription — value intentionally unused
  useTimezoneStore(state => state.timezone)

  return (
    <ul>
      {items.map((ts, i) => (
        <li key={i} data-testid={`cell-${i}`}>
          {ts.format('time')}
        </li>
      ))}
    </ul>
  )
}

beforeEach(() => {
  setCurrentTimezone('UTC')
  useTimezoneStore.getState().setTimezone('UTC', false)
})

describe('Pattern B re-render verification', () => {
  it('re-renders iterator cells when timezone store updates', () => {
    const items = [new Timestamp(EPOCH_MS)]
    render(<PatternBComponent items={items} />)

    const cellBefore = screen.getByTestId('cell-0').textContent
    // Should display UTC time (10:00 AM or similar)

    flushSync(() => {
      setCurrentTimezone('America/Chicago')
      useTimezoneStore.getState().setTimezone('America/Chicago', true)
    })

    const cellAfter = screen.getByTestId('cell-0').textContent
    // Should now display Chicago time (5:00 AM or similar) — must differ
    expect(cellAfter).not.toBe(cellBefore)
  })
})
