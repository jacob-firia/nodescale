// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * `deviceOnly` is an option, off by default (`freshness-dot.test.tsx` pins the
 * default): a device page's header dot speaks for its device alone, so it waits
 * for the page to register the device's contact rather than drawing the fleet's
 * dot first, and it never asks for the fleet's poll cycle.
 */
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { cleanup, renderWithProviders, screen } from '../../test-utils/render'
import { Timestamp } from '../../lib/timestamp'
import {
  FreshnessProvider,
  useDeviceContactFreshness,
} from '../../lib/freshness'
import { FreshnessDot } from './freshness-dot'

const NOW = Date.now()

/** Every `enabled` the dot passed the fleet read, in render order. */
let fleetAsked: boolean[] = []

vi.mock('../../../entities/mesh/api/use-fleet-poll-schedule', () => ({
  useFleetPollSchedule: ({ enabled = true }: { enabled?: boolean } = {}) => {
    fleetAsked.push(enabled)
    return {
      data: {
        serverNow: new Timestamp(NOW),
        meshes: [
          {
            mesh: 'subghz',
            protocol: 'wisun',
            cycleStartedAt: new Timestamp(NOW - 10_000),
            nextCycleAt: new Timestamp(NOW + 13_000),
            pollReplies: 38,
            pollTargets: 102,
            completedReplies: 102,
            completedTargets: 102,
            measuredPeriodSec: 50,
            sweepInProgress: false,
          },
        ],
      },
      dataUpdatedAt: NOW,
    }
  },
}))

vi.mock('../../../entities/node/api/use-poll-schedule', () => ({
  usePollSchedule: () => ({ data: undefined, dataUpdatedAt: 0 }),
}))

beforeEach(() => {
  fleetAsked = []
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function DeviceDot({ registered }: { readonly registered: boolean }) {
  useDeviceContactFreshness(
    registered
      ? {
          lastSeen: new Timestamp(NOW - 5_000),
          online: true,
          failedPolls: 0,
          maxFailedPolls: 3,
          nextPollAt: new Timestamp(NOW + 10_000),
          pollIntervalSec: 15,
        }
      : null
  )
  return <FreshnessDot deviceOnly label />
}

describe('FreshnessDot — deviceOnly', () => {
  test('draws nothing, and asks nothing of the fleet, until the device registers', () => {
    renderWithProviders(
      <FreshnessProvider>
        <DeviceDot registered={false} />
      </FreshnessProvider>
    )

    expect(screen.queryByRole('button')).not.toBeInTheDocument()
    expect(fleetAsked.length).toBeGreaterThan(0)
    expect(fleetAsked.every(enabled => !enabled)).toBe(true)
  })

  test("is the device's dot once it registers, word and panel included", async () => {
    renderWithProviders(
      <FreshnessProvider>
        <DeviceDot registered />
      </FreshnessProvider>
    )

    const dot = await screen.findByRole('button')
    expect(dot.getAttribute('aria-label')).toBe('Live: Mesh: device responding')
    expect(fleetAsked.every(enabled => !enabled)).toBe(true)

    await userEvent.hover(dot)
    expect(await screen.findByText('Updated')).toBeInTheDocument()
    expect(screen.queryByText('Poll replies')).not.toBeInTheDocument()
  })
})
