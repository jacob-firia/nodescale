// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What a confirmed write refreshes, proven through a real control.
 *
 * Confirmation is the moment the device has echoed the value. Every surface
 * that renders that value from a query has to refetch then — the write's own
 * accept-time refresh ran before the echo and fetched the pre-write state.
 * The device view model is one of those surfaces: the mode card, a kind's
 * device table and the device header all read it, and nothing pushes it to the
 * browser, so without a refetch at confirmation they keep the pre-echo state
 * until the fleet poll comes round.
 *
 * The identify toggle is the simplest control on `useSyncStatus`; the
 * refresh lives in the hook, so it holds for every control built on it.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'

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
import { deviceKeys } from '../../../entities/device/api/device.keys'
import { POLL_INTERVAL_MS } from '../../../shared/hooks/use-sync-status'
import { IdentifyToggleButton } from './identify-node-toggle-button'
import { NODE_SET } from '../../../shared/config'

const NODE_ID = 'WP-CONFIRM-1'
const TICK_MS = POLL_INTERVAL_MS + 500

function pendingEntry() {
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

/** Press the toggle and let the sync hook run for a few of its polls. */
async function pressAndWait(): Promise<string[]> {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  const invalidate = vi.spyOn(client, 'invalidateQueries')
  render(
    <QueryClientProvider client={client}>
      <MantineProvider env="test">
        <MemoryRouter>
          <IdentifyToggleButton nodeId={NODE_ID} doId={false} isOnline />
        </MemoryRouter>
      </MantineProvider>
    </QueryClientProvider>
  )
  const user = userEvent.setup({
    advanceTimers: vi.advanceTimersByTime.bind(vi),
  })
  await user.click(screen.getByRole('button', { name: 'Identify Device' }))
  // The press's own accept-time invalidations are not the subject here.
  invalidate.mockClear()
  await vi.advanceTimersByTimeAsync(TICK_MS * 3)
  return invalidate.mock.calls.map(([arg]) =>
    JSON.stringify((arg as { queryKey: unknown }).queryKey)
  )
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  vi.mocked(mutateResource).mockResolvedValue({ status: 'success' })
})

afterEach(() => {
  vi.useRealTimers()
  vi.clearAllMocks()
  cleanup()
})

describe('when the device confirms a write', () => {
  it('refreshes the device view models', async () => {
    vi.mocked(fetchResource)
      .mockResolvedValueOnce(response({ do_id: pendingEntry() })) // in flight
      .mockResolvedValue(response(null)) // delivered and deleted

    const keys = await pressAndWait()

    expect(vi.mocked(toast).success).toHaveBeenCalled()
    expect(keys).toContain(JSON.stringify(deviceKeys.viewModels()))
  })

  it('does not refresh them while the write is still in flight', async () => {
    // The refresh belongs to the verdict. Refetching before the echo would
    // fetch the pre-write state and add nothing.
    vi.mocked(fetchResource).mockResolvedValue(
      response({ do_id: pendingEntry() })
    )

    const keys = await pressAndWait()

    expect(vi.mocked(toast).success).not.toHaveBeenCalled()
    expect(keys).not.toContain(JSON.stringify(deviceKeys.viewModels()))
  })
})
