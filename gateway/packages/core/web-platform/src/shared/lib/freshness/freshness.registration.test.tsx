// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The miss ladder has to survive the trip from the API payload to the dot.
 *
 * `computeContactColor` is covered by `freshness.poll-rules.test.ts` and was
 * correct all along — and the dot still went green straight to red on a live
 * gateway, because the registration hook's update gate did not watch the poll
 * fields. A device dropping polls changes ONLY those fields until it finally
 * goes offline, so the registry kept serving the schedule it captured at mount
 * and the correct rule was fed a stale input for the entire ladder.
 *
 * These tests assert the wiring, not the arithmetic: change one poll fact on
 * the payload, and the registered entry has to move.
 */
import { describe, expect, test } from 'vitest'
import { renderWithProviders, screen, cleanup } from '../../test-utils/render'
import { afterEach } from 'vitest'
import { Timestamp } from '../timestamp'
import { FreshnessProvider, useFreshness } from './freshness.context'
import { useDeviceContactFreshness } from './use-freshness-sources'
import type { ContactBearing } from './use-freshness-sources'

afterEach(cleanup)

/** Renders the registered entry's colour and miss line as plain text.
 *
 * Reads the device entry's own colour: the subject here is this one entry,
 * so the assertion names it directly.
 */
function Probe() {
  const { entries } = useFreshness()
  const device = entries.find(e => e.key === 'device-contact')
  return (
    <>
      <span data-testid="worst">{device?.color ?? 'none'}</span>
      <span data-testid="failed">
        {String(device?.poll?.failedPolls ?? 'none')}
      </span>
      <span data-testid="interval">
        {String(device?.poll?.pollIntervalSec ?? 'none')}
      </span>
    </>
  )
}

function Harness({ contact }: { contact: ContactBearing }) {
  useDeviceContactFreshness(contact)
  return <Probe />
}

const LAST_SEEN = new Timestamp(1_700_000_000_000)

function contact(overrides: Partial<ContactBearing> = {}): ContactBearing {
  return {
    lastSeen: LAST_SEEN,
    online: true,
    failedPolls: 0,
    maxFailedPolls: 3,
    nextPollAt: new Timestamp(1_700_000_005_000),
    pollIntervalSec: 5,
    ...overrides,
  }
}

describe('device contact registration', () => {
  test('a missed poll reaches the dot while the device is still online', () => {
    const { rerender } = renderWithProviders(
      <FreshnessProvider>
        <Harness contact={contact()} />
      </FreshnessProvider>
    )
    expect(screen.getByTestId('worst').textContent).toBe('green')

    // The ONLY thing that changed is the miss count — `online` is still true,
    // `lastSeen` has not moved (a failed poll produces no new contact). This
    // is the exact shape of update a change check on those two fields drops.
    rerender(
      <FreshnessProvider>
        <Harness contact={contact({ failedPolls: 1 })} />
      </FreshnessProvider>
    )

    expect(screen.getByTestId('failed').textContent).toBe('1')
    expect(screen.getByTestId('worst').textContent).toBe('yellow')
  })

  test('the ladder ends grey once the gateway calls the device offline', () => {
    const { rerender } = renderWithProviders(
      <FreshnessProvider>
        <Harness contact={contact({ failedPolls: 1 })} />
      </FreshnessProvider>
    )
    expect(screen.getByTestId('worst').textContent).toBe('yellow')

    rerender(
      <FreshnessProvider>
        <Harness contact={contact({ failedPolls: 3, online: false })} />
      </FreshnessProvider>
    )
    expect(screen.getByTestId('worst').textContent).toBe('gray')
  })

  test('a cadence change alone reaches the popover', () => {
    // Going offline switches the gateway to its 30 s retry interval; the
    // countdown lies if the registry is still holding the 5 s runtime one.
    const { rerender } = renderWithProviders(
      <FreshnessProvider>
        <Harness contact={contact()} />
      </FreshnessProvider>
    )
    expect(screen.getByTestId('interval').textContent).toBe('5')

    rerender(
      <FreshnessProvider>
        <Harness contact={contact({ pollIntervalSec: 30 })} />
      </FreshnessProvider>
    )
    expect(screen.getByTestId('interval').textContent).toBe('30')
  })
})
