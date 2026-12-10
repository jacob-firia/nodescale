// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * IdentifyToggleButton — mesh-timeout honesty.
 *
 * Enabling identify on an unreachable-but-not-yet-offline device shows the
 * "sync timed out" toast, and the toggle must not then read "Stop
 * Identifying", nor may the queued write fire the LEDs whenever the device
 * next reconnects. These tests set up exactly that case: the sync endpoint keeps answering `pending` (the gateway
 * cannot reach the device, so the write never confirms) while the device still
 * reads as online.
 *
 * There is no client-side DELETE on timeout. The one-shot lifecycle keeps a
 * stale value from flashing back: `node.do_id` is RW, so the gateway resolves
 * it within a poll or fails it — there is nothing outstanding by the time a
 * 30 s client timeout fires.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { renderWithProviders, screen, cleanup } from '../../../shared/test-utils/render'
import { IdentifyToggleButton } from './identify-node-toggle-button'

vi.mock('../../../shared/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../shared/lib/api-client')>()),
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
}))

import { fetchResource, mutateResource } from '../../../shared/lib/api-client'
import { NODE_SET } from '../../../shared/config'

const NODE_ID = 'WP-TEST-1'
/** Must track the button's own `timeoutMs`. Sized so the gateway gets to rule
 *  on a one-shot (one missed poll) before the client gives up on it. */
const IDENTIFY_TIMEOUT_MS = 30_000

/** Sync response for a write the mesh cannot deliver: the property stays
 *  pending forever and the device is still considered online. Only the
 *  fields the hook reads are shaped here — the real Zod parse is bypassed
 *  by the api-client mock. */
const STUCK_PENDING_SYNC = {
  nodeId: NODE_ID,
  online: true,
  properties: {
    [NODE_SET]: {
      do_id: {
        desired: true,
        reported: false,
        syncStatus: 'pending',
        sentAt: null,
        pendingSince: '2026-08-06T17:00:00Z',
        errorMessage: null,
      },
    },
  },
}

describe('IdentifyToggleButton after a mesh timeout', () => {
  beforeEach(() => {
    // shouldAdvanceTime keeps userEvent's internal waits from deadlocking
    // against the faked clock; advanceTimersByTime drives the hook's safety
    // timeout deterministically.
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.mocked(fetchResource).mockResolvedValue(STUCK_PENDING_SYNC)
    vi.mocked(mutateResource).mockResolvedValue({ status: 'success' })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.clearAllMocks()
    cleanup()
  })

  function setup() {
    const user = userEvent.setup({
      advanceTimers: vi.advanceTimersByTime.bind(vi),
    })
    renderWithProviders(
      <MemoryRouter>
        <IdentifyToggleButton nodeId={NODE_ID} doId={false} isOnline />
      </MemoryRouter>
    )
    return { user }
  }

  it('shows the optimistic active state while the sync is in flight', async () => {
    const { user } = setup()

    await user.click(screen.getByRole('button', { name: 'Identify Device' }))

    // The control keeps showing what the operator asked for. It does not offer
    // a cancel: a one-shot is resolved by the gateway within a poll, so there
    // is no window in which "cancel" would mean anything.
    const active = await screen.findByRole('button', {
      name: 'Stop Identifying',
    })
    expect(active).toHaveAttribute('aria-pressed', 'true')
  })

  it('reverts to the reported (off) state when the sync times out', async () => {
    const { user } = setup()

    await user.click(screen.getByRole('button', { name: 'Identify Device' }))
    await screen.findByRole('button', { name: 'Stop Identifying' })

    vi.advanceTimersByTime(IDENTIFY_TIMEOUT_MS + 1_000)

    // Deriving `desired: true` from the frozen sync cache would leave the
    // button pressed forever.
    const button = await screen.findByRole('button', {
      name: 'Identify Device',
    })
    expect(button).toHaveAttribute('aria-pressed', 'false')
  })

  it('issues no DELETE when the sync times out', async () => {
    const { user } = setup()

    await user.click(screen.getByRole('button', { name: 'Identify Device' }))
    await screen.findByRole('button', { name: 'Stop Identifying' })

    vi.advanceTimersByTime(IDENTIFY_TIMEOUT_MS + 1_000)
    await screen.findByRole('button', { name: 'Identify Device' })

    // The timeout stops claiming a cancellation it cannot perform. The
    // client has just admitted it does not know the device's state, which is
    // the worst moment to write over a value the tag orchestrator may own.
    // If do_id ever does stay lit, the failure belongs to the
    // subsystem that owns the property rather than being masked here.
    const calls = vi.mocked(mutateResource).mock.calls
    expect(calls.some(([, method]) => method === 'DELETE')).toBe(false)
  })
})
