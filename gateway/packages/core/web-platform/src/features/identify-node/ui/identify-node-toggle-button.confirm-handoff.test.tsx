// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The handoff at confirmation, proven on the surface that flickers.
 *
 * This control renders from two sources: the operator's intent while a write
 * is riding, and the device's own value once the device has echoed it.
 * Confirmation is the moment it hands off from the first to the second — and
 * the handoff is not instantaneous. The verdict arrives on the sync endpoint,
 * while the value the button falls back to (`doId`) lives on the node
 * detail query and does not change until that query has been refetched.
 *
 * Dropping the intent the instant the verdict lands therefore leaves a window
 * one refetch round trip wide, in which the button renders the value that was
 * true *before* the press — seen live as a flick back to the previous state
 * the moment the spinner clears. Nothing shortens that window: the
 * invalidation refetch is the only route back to a correct value.
 *
 * These tests hold both ends. The confirmed value must survive until the
 * device read has actually landed, and it must not survive one moment longer —
 * a hold that outlives its own refresh would pin the button to a stale intent
 * and hide the device from the operator, which is the opposite failure.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  cleanup,
  renderWithProviders,
  screen,
} from '../../../shared/test-utils/render'

vi.mock('../../../shared/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../shared/lib/api-client')>()),
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
}))

vi.mock('sonner', () => ({
  toast: Object.assign(vi.fn(), {
    info: vi.fn(),
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    dismiss: vi.fn(),
  }),
}))

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import { toast } from 'sonner'
import { IdentifyToggleButton } from './identify-node-toggle-button'
import { POLL_INTERVAL_MS } from '../../../shared/hooks/use-sync-status'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { NODE_SET } from '../../../shared/config'

const NODE_ID = 'WP-HANDOFF-1'
/** One sync poll tick, with slack for the interval to fire. */
const TICK_MS = POLL_INTERVAL_MS + 500
/** Detail-query cadence for the release test; well under one sync tick. */
const DETAIL_POLL_MS = 500

// --- The device, as the detail query sees it -------------------------------

/** What the device currently reports for `do_id`. */
let deviceDoId = false
/** When set, every read after the first hangs — models the refetch window. */
let stallRefetches = false
let detailReads = 0

const detailFetch = vi.fn(async () => {
  detailReads += 1
  if (stallRefetches && detailReads > 1) {
    // Never settles: the invalidation the hook fires at confirmation is still
    // outstanding, which is exactly the window under test.
    await new Promise<void>(() => {})
  }
  return { id: NODE_ID, doId: deviceDoId }
})

/**
 * Stands in for every surface that renders this button. `doId` is never a
 * constant in the app — it is a field on the node detail query, the same
 * query the sync hook invalidates when a write confirms.
 */
function IdentifyFromDetail({ pollMs }: { readonly pollMs?: number }) {
  const { data } = useQuery({
    queryKey: nodeKeys.detail(NODE_ID),
    queryFn: detailFetch,
    refetchInterval: pollMs,
  })
  return (
    <IdentifyToggleButton
      nodeId={NODE_ID}
      doId={data?.doId ?? false}
      isOnline
    />
  )
}

// --- Sync endpoint shapes --------------------------------------------------

function entry(overrides: Record<string, unknown> = {}) {
  return {
    desired: true,
    reported: false,
    syncStatus: 'pending',
    quality: 'good',
    autoCaptured: false,
    stuck: false,
    reason: null,
    pendingSince: '2026-08-18T15:00:00Z',
    sentAt: null,
    errorMessage: null,
    undoValue: null,
    isWritable: true,
    isPersistent: false,
    isVolatile: false,
    ...overrides,
  }
}

function response(props: Record<string, unknown> | null) {
  return {
    nodeId: NODE_ID,
    online: true,
    properties: props === null ? {} : { [NODE_SET]: props },
    timestamp: '2026-08-18T15:00:01Z',
  }
}

/** A press that the gateway sees ride, then confirms (one-shot deleted). */
function syncConfirmsThePress() {
  vi.mocked(fetchResource)
    .mockResolvedValueOnce(response({ do_id: entry() })) // seen in flight
    .mockResolvedValue(response(null)) // delivered → deleted
}

async function press(pollMs?: number) {
  const user = userEvent.setup({
    advanceTimers: vi.advanceTimersByTime.bind(vi),
  })
  renderWithProviders(
    <MemoryRouter>
      <IdentifyFromDetail pollMs={pollMs} />
    </MemoryRouter>
  )
  // Let the first detail read land so the button starts from the device value.
  await vi.advanceTimersByTimeAsync(50)
  await user.click(screen.getByRole('button', { name: 'Identify Device' }))
}

beforeEach(() => {
  deviceDoId = false
  stallRefetches = false
  detailReads = 0
  detailFetch.mockClear()
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.mocked(mutateResource).mockResolvedValue({ status: 'success' })
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
  cleanup()
})

describe('the confirmed value across the handoff', () => {
  it('stays on screen while the device read it triggered is still in flight', async () => {
    stallRefetches = true
    syncConfirmsThePress()

    await press()
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    // The gateway has ruled: the device took the write.
    expect(vi.mocked(toast).success).toHaveBeenCalledWith(
      'Device is identifying',
      expect.anything()
    )
    // Its refetch has not answered yet, so the only other source the button
    // has is the pre-press value. Falling back to it here is the flicker.
    expect(
      screen.getByRole('button', { name: 'Stop Identifying' })
    ).toHaveAttribute('aria-pressed', 'true')
  })

  it('is released once the device read lands, leaving the device in charge', async () => {
    syncConfirmsThePress()

    await press(DETAIL_POLL_MS)
    // The device echoed the write — that is what the gateway just confirmed.
    deviceDoId = true
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(vi.mocked(toast).success).toHaveBeenCalled()
    expect(
      screen.getByRole('button', { name: 'Stop Identifying' })
    ).toBeInTheDocument()

    // The LEDs stop on their own (the firmware expires identify). Nothing is
    // holding the old intent after that, so the button follows the device down.
    // A hold that outlived its refresh would pin this to "Stop Identifying".
    deviceDoId = false
    await vi.advanceTimersByTimeAsync(DETAIL_POLL_MS * 4)

    expect(
      await screen.findByRole('button', { name: 'Identify Device' })
    ).toHaveAttribute('aria-pressed', 'false')
  })
})
