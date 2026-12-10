// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The dot has two panels and shows exactly one of them.
 *
 * The rules modules cover what each panel says; this covers the branch — that
 * registering a device-contact source is what switches scopes, and that
 * neither renders the connection lines the dot does not show.
 */
import { describe, expect, test, afterEach, beforeEach, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { renderWithProviders, screen, cleanup } from '../../test-utils/render'
import { Timestamp } from '../../lib/timestamp'
import { FreshnessProvider } from '../../lib/freshness'
import { useDeviceContactFreshness } from '../../lib/freshness'
import { FreshnessDot } from './freshness-dot'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

/**
 * Both panels read live endpoints; neither transport is the subject here.
 *
 * Anchored to the real clock: the panels compare the query's `dataUpdatedAt`
 * against `Date.now()` to decide whether the live read has stalled, so a
 * fixed epoch would render every fixture as months stale.
 */
const NOW = Date.now()

function meshCycle(overrides: Record<string, unknown> = {}) {
  return {
    mesh: 'subghz',
    protocol: 'wisun',
    cycleStartedAt: new Timestamp(NOW - 10_000),
    nextCycleAt: new Timestamp(NOW + 13_000),
    pollReplies: 38,
    pollTargets: 102,
    completedReplies: 99,
    completedTargets: 102,
    measuredPeriodSec: 50,
    sweepInProgress: false,
    ...overrides,
  }
}

function freshFleetRead(
  meshes: Record<string, unknown>[] = [meshCycle()],
  serverNow = NOW
) {
  return {
    data: { serverNow: new Timestamp(serverNow), meshes },
    dataUpdatedAt: serverNow,
  }
}

let fleetRead = freshFleetRead()
let deviceRead: { data: unknown; dataUpdatedAt: number } = {
  data: undefined,
  dataUpdatedAt: 0,
}

vi.mock('../../../entities/mesh/api/use-fleet-poll-schedule', () => ({
  useFleetPollSchedule: () => fleetRead,
}))

vi.mock('../../../entities/node/api/use-poll-schedule', () => ({
  usePollSchedule: () => deviceRead,
}))

beforeEach(() => {
  fleetRead = freshFleetRead()
  deviceRead = { data: undefined, dataUpdatedAt: 0 }
})

function WithDevice() {
  useDeviceContactFreshness({
    lastSeen: new Timestamp(1_700_000_000_000),
    online: true,
    failedPolls: 0,
    maxFailedPolls: 3,
    nextPollAt: new Timestamp(1_700_000_005_000),
    pollIntervalSec: 5,
  })
  return <FreshnessDot />
}

async function openDot() {
  await userEvent.hover(screen.getByRole('button'))
}

describe('FreshnessDot — which panel appears', () => {
  test('a page with no device shows the fleet poll cycle', async () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()

    expect(await screen.findByText('Poll replies')).toBeInTheDocument()
    expect(screen.getByText('38/102 (37%)')).toBeInTheDocument()
    expect(screen.getByText('Next poll cycle')).toBeInTheDocument()
    expect(screen.queryByText('Updated')).not.toBeInTheDocument()
  })

  test('a page with a device shows that device instead', async () => {
    renderWithProviders(
      <FreshnessProvider>
        <WithDevice />
      </FreshnessProvider>
    )

    await openDot()

    expect(await screen.findByText('Updated')).toBeInTheDocument()
    expect(screen.queryByText('Poll replies')).not.toBeInTheDocument()
  })
})

describe('FreshnessDot — a mesh per radio', () => {
  test('each mesh has its own dot and its own named rows', async () => {
    fleetRead = freshFleetRead([
      meshCycle(),
      meshCycle({
        mesh: '2p4ghz',
        protocol: 'thread',
        pollReplies: 1,
        pollTargets: 3,
        completedReplies: 0,
        completedTargets: 3,
      }),
    ])

    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    const button = screen.getByRole('button')
    expect(
      [...button.querySelectorAll('[data-dot-color]')].map(dot =>
        dot.getAttribute('data-dot-color')
      )
    ).toEqual(['green', 'red'])
    expect(button).toHaveAccessibleName(
      'Wi-SUN last poll cycle: 99 of 102 devices responded; Thread last poll cycle: 0 of 3 devices responded'
    )

    await openDot()
    expect(await screen.findByText('Wi-SUN')).toBeInTheDocument()
    expect(screen.getByText('Thread')).toBeInTheDocument()
    expect(screen.getByText('38/102 (37%)')).toBeInTheDocument()
    expect(screen.getByText('1/3 (33%)')).toBeInTheDocument()
  })

  test('one mesh is not named, as there is nothing to tell it from', async () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')
    expect(screen.queryByText('Wi-SUN')).not.toBeInTheDocument()
  })
})

describe('FreshnessDot — the fleet panel is the cycle rows', () => {
  test('shows the cycle and nothing else', async () => {
    // An external feed's observation age is not listed: it belongs on that
    // feed's own surfaces rather than inside a popover about mesh polling.
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.getByText('Next poll cycle')).toBeInTheDocument()
    expect(screen.queryByText('Site feed')).not.toBeInTheDocument()
  })

  test('between sweeps, the count stands alone', async () => {
    // The header dot two pixels away already carries the verdict colour, so
    // the row repeats neither it nor any other indicator — no spinner, no
    // glyph, just the frozen count.
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.queryByTestId('panel-row-loader')).not.toBeInTheDocument()
    expect(screen.queryByTestId('panel-row-dot')).not.toBeInTheDocument()
  })

  test('mid-sweep, marks the count as in flight', async () => {
    // A sweep is filling the count, so grading it would be premature. The
    // spinner is the one indicator the row ever carries.
    fleetRead = freshFleetRead([meshCycle({ sweepInProgress: true })])

    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.getByTestId('panel-row-loader')).toBeInTheDocument()
    expect(screen.queryByTestId('panel-row-dot')).not.toBeInTheDocument()
  })

  test('never renders a Last cycle row', async () => {
    // The in-flight spinner reconciles the filling count with the dot's
    // colour, with one fewer number on screen than a Last cycle row.
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.queryByText('Last cycle')).not.toBeInTheDocument()
  })
})

describe('FreshnessDot — lines it never shows', () => {
  test.each([
    'Connection',
    'Browser → Gateway',
    'Live updates active',
    'Observed by gateway',
  ])('never renders %s', async label => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.queryByText(label)).not.toBeInTheDocument()
  })
})

describe('FreshnessDot — the staleness guard', () => {
  test('opening onto old fleet data dashes the countdown without an alarm', async () => {
    // The popover just mounted, so the visibility grace covers the catch-up
    // read: the fictional number is dashed, but no caption alarms about a
    // pause that is Chrome's own doing. The caption path (grace expired,
    // reads genuinely dead) is pinned in the rules tests.
    fleetRead = freshFleetRead(
      [
        meshCycle({
          cycleStartedAt: new Timestamp(NOW - 130_000),
          nextCycleAt: new Timestamp(NOW - 107_000),
        }),
      ],
      NOW - 120_000
    )

    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Next poll cycle')

    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.queryByText(/^Data from/)).not.toBeInTheDocument()
    expect(screen.queryByText(/^-\d+s$/)).not.toBeInTheDocument()
  })

  test('opening onto old device data dashes without an alarm too', async () => {
    deviceRead = {
      data: {
        serverNow: new Timestamp(NOW - 120_000),
        online: true,
        lastSeen: new Timestamp(NOW - 123_000),
        nextPollAt: new Timestamp(NOW - 103_000),
        pollIntervalSec: 20,
        failedPolls: 0,
        maxFailedPolls: 3,
        attemptInFlight: false,
        attemptDeadlineAt: null,
      },
      dataUpdatedAt: NOW - 120_000,
    }

    renderWithProviders(
      <FreshnessProvider>
        <WithDevice />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Next poll')

    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.queryByText(/^Data from/)).not.toBeInTheDocument()
  })

  test('a read keeping pace shows no stale caption', async () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    await openDot()
    await screen.findByText('Poll replies')

    expect(screen.queryByText('—')).not.toBeInTheDocument()
    expect(screen.queryByText(/^Data from/)).not.toBeInTheDocument()
  })
})

describe('FreshnessDot — the opt-in label', () => {
  test('shows "Live" beside a green dot, in the name too, when asked', () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot label />
      </FreshnessProvider>
    )

    expect(screen.getByText('Live')).toBeInTheDocument()
    expect(screen.getByRole('button').getAttribute('aria-label')).toMatch(
      /^Live: /
    )
  })

  test('draws the word in the small caption size, as the header boards do', () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot label />
      </FreshnessProvider>
    )
    expect(screen.getByText('Live')).toHaveAttribute('data-size', 'xs')
  })

  test('shows no word unless asked, so a console that wants the dot alone keeps it', () => {
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot />
      </FreshnessProvider>
    )

    expect(screen.queryByText('Live')).not.toBeInTheDocument()
  })

  test('never reads "Live" while a mesh is behind', () => {
    fleetRead = freshFleetRead([meshCycle({ completedReplies: 10 })])
    renderWithProviders(
      <FreshnessProvider>
        <FreshnessDot label />
      </FreshnessProvider>
    )

    expect(screen.queryByText('Live')).not.toBeInTheDocument()
  })
})
