// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The episode-evidence gate, proven on the surface that felt it.
 *
 * The sync endpoint deletes a delivered one-shot (success arrives as an
 * absence) and keeps a failed one as ERROR until the next write replaces it.
 * So a snapshot read before this press's write existed shows absence or a
 * stale terminal state. Resolving a fresh press against either would report
 * "confirmed" with zero evidence, or an instant error borrowed from the
 * previous attempt.
 *
 * Two evidence sources may resolve an episode, and nothing else:
 *  1. the entry was observed unsettled after the press (the slow path), or
 *  2. a snapshot provably postdating the write shows a settled state (the
 *     fast path — delivery beat the 2 s poll, so the entry was already
 *     deleted by the time anyone looked; without this the toast hung on
 *     "waiting" until the safety timeout while the device had long obeyed,
 *     observed live against MockNet).
 *
 * Driven at the component layer with fake timers, the same way the timeout
 * tests drive the 30 s timeout — each poll answer is the next mockFetch
 * resolution, advanced by the hook's own 2 s cadence. Stale snapshots are
 * modeled the way they actually arrive: seeded into the shared query cache
 * by another consumer before the press, with the live fetch left hanging.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useEffect, useRef } from 'react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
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
import { syncStatusKeys } from '../../../shared/lib/sync-status.keys'
import { nodeKeys } from '../../../entities/node/api/node.keys'
import { NODE_SET } from '../../../shared/config'

const NODE_ID = 'WP-EP-1'
/** One poll tick, with slack for the interval to fire. */
const TICK_MS = POLL_INTERVAL_MS + 500

function entry(overrides: Record<string, unknown> = {}) {
  return {
    desired: true,
    reported: false,
    syncStatus: 'pending',
    quality: 'good',
    autoCaptured: false,
    stuck: false,
    reason: null,
    pendingSince: '2026-08-16T15:00:00Z',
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
    timestamp: '2026-08-16T15:00:01Z',
  }
}

const mockFetch = vi.mocked(fetchResource)
const mockToast = vi.mocked(toast)

beforeEach(() => {
  listFetch.mockClear()
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.mocked(mutateResource).mockResolvedValue({ status: 'success' })
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
  cleanup()
})

/**
 * Plays the part of any other consumer of the shared sync query key (the
 * properties tab, fleet sync) that populated the cache before the press.
 */
function SeedSyncCache({ snapshot }: { readonly snapshot: unknown }) {
  const queryClient = useQueryClient()
  const seeded = useRef(false)
  useEffect(() => {
    if (seeded.current) return
    seeded.current = true
    queryClient.setQueryData(syncStatusKeys.detail(NODE_ID), snapshot)
  }, [queryClient, snapshot])
  return null
}

/**
 * Any list-backed surface rendering this device — the commissioning wizard's
 * table reads `doId` straight off its row, so a list that never refetches
 * shows a button whose label contradicts the device.
 */
const listFetch = vi.fn(async () => [{ id: NODE_ID, doId: true }])

function NodeListProbe() {
  useQuery({
    queryKey: nodeKeys.list({}),
    queryFn: listFetch,
  })
  return null
}

async function pressIdentify(staleCacheSnapshot?: unknown) {
  const user = userEvent.setup({
    advanceTimers: vi.advanceTimersByTime.bind(vi),
  })
  renderWithProviders(
    <MemoryRouter>
      {staleCacheSnapshot !== undefined && (
        <SeedSyncCache snapshot={staleCacheSnapshot} />
      )}
      <NodeListProbe />
      <IdentifyToggleButton nodeId={NODE_ID} doId={false} isOnline />
    </MemoryRouter>
  )
  // Let the seed effect run and the clock move past its dataUpdatedAt stamp,
  // so the press is unambiguously later than the cached snapshot.
  await vi.advanceTimersByTimeAsync(50)
  await user.click(screen.getByRole('button', { name: 'Identify Device' }))
}

/** A fetch that never answers — isolates the seeded cache as the only data. */
function hangFetches() {
  mockFetch.mockReturnValue(new Promise(() => {}) as never)
}

describe('what may NOT resolve a press: snapshots older than the write', () => {
  it('a pre-press cached absence does not confirm — "never written" and "delivered" read the same, and only one of them is true', async () => {
    hangFetches()

    await pressIdentify(response(null))
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.success).not.toHaveBeenCalled()
    // The press is still honestly in flight, not resolved.
    expect(
      screen.getByRole('button', { name: 'Stop Identifying' })
    ).toBeInTheDocument()
  })

  it('a pre-press cached ERROR from the previous attempt does not fail this one', async () => {
    hangFetches()

    await pressIdentify(
      response({
        do_id: entry({
          syncStatus: 'error',
          errorMessage: 'Not delivered — try again',
        }),
      })
    )
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.error).not.toHaveBeenCalled()
  })

  it('a pre-press cached SYNCED entry does not confirm either', async () => {
    hangFetches()

    await pressIdentify(
      response({ do_id: entry({ syncStatus: 'synced', reported: true }) })
    )
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.success).not.toHaveBeenCalled()
  })
})

describe('what resolves a press once it has been seen in flight', () => {
  it('pending → absence confirms with the command copy: the delivered one-shot was deleted by the endpoint', async () => {
    mockFetch
      .mockResolvedValueOnce(response({ do_id: entry() })) // evidence
      .mockResolvedValue(response(null)) // delivered → deleted

    await pressIdentify()
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.info).toHaveBeenCalledWith(
      'Identify sent — waiting for the device',
      expect.anything()
    )
    expect(mockToast.success).toHaveBeenCalledWith(
      'Device is identifying',
      expect.anything()
    )
  })

  it('a delivery faster than the poll still confirms: repeated post-write absence is proof, not silence', async () => {
    // The mock one-shot is delivered before anyone polls — every snapshot
    // after the press already shows the entry deleted. The first post-press
    // update could still be an in-flight pre-write straggler, so the hook
    // waits for a second one before believing it.
    mockFetch.mockResolvedValue(response(null))

    await pressIdentify()
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.success).toHaveBeenCalledWith(
      'Device is identifying',
      expect.anything()
    )
  })

  it('confirmation refreshes list-backed surfaces, not only the detail views', async () => {
    mockFetch
      .mockResolvedValueOnce(response({ do_id: entry() }))
      .mockResolvedValue(response(null))

    await pressIdentify()
    const beforeConfirm = listFetch.mock.calls.length
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.success).toHaveBeenCalled()
    // The row the button was rendered from is re-read once the device has
    // actually echoed — the write's own accept-time invalidation fetched the
    // pre-echo value, which is what left the label contradicting the device.
    expect(listFetch.mock.calls.length).toBeGreaterThan(beforeConfirm)
  })

  it('pending → error fails, with the gateway’s own message', async () => {
    mockFetch
      .mockResolvedValueOnce(response({ do_id: entry() }))
      .mockResolvedValue(
        response({
          do_id: entry({
            syncStatus: 'error',
            errorMessage: 'Not delivered — try again',
          }),
        })
      )

    await pressIdentify()
    await vi.advanceTimersByTimeAsync(TICK_MS * 3)

    expect(mockToast.error).toHaveBeenCalledWith(
      'Not delivered — try again',
      expect.anything()
    )
  })
})
