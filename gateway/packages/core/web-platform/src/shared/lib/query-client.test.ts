// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The contract every write inherits.
 *
 * A mutation's author knows what they changed. They do not reliably know
 * every surface that shows it: the fleet tiles, the mode distribution, the
 * device tables and the pack totals are on other pages, written by other
 * people, and nothing in the mutation's own file mentions them. Asking each write to remember that
 * list is how the list goes out of date — silently, because the surface that
 * falls behind is not the surface anyone is looking at when they add a write.
 *
 * So the refresh is the default and skipping it is the deliberate act. These
 * pin that direction: a mutation that says nothing about the refresh gets it,
 * and one that suppresses its toast has still said nothing about it. What the
 * refresh covers is pinned in `query-client.post-write.test.ts`.
 */

import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'

const refreshAfterWrite = vi.fn()

vi.mock('./query/post-write-refresh', () => ({
  refreshAfterWrite,
  resetPostWriteRefresh: vi.fn(),
}))

const showSuccessToast = vi.fn()
vi.mock('./toast', () => ({
  showSuccessToast,
  showErrorToast: vi.fn(),
}))

const { queryClient } = await import('./query-client')

type MutationMeta = {
  skipToast?: boolean
  skipPostWriteRefresh?: boolean
  successMessage?: string
}

/** Drive one successful mutation through the shared cache, as the app would. */
async function runMutation(meta?: MutationMeta): Promise<void> {
  const mutation = queryClient.getMutationCache().build(
    queryClient,
    {
      mutationFn: async () => 'ok',
      ...(meta ? { meta } : {}),
    },
    undefined
  )
  await mutation.execute(undefined)
}

describe('what a successful write refreshes by default', () => {
  beforeEach(() => {
    refreshAfterWrite.mockClear()
    showSuccessToast.mockClear()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('refreshes when the mutation says nothing', async () => {
    await runMutation()
    expect(refreshAfterWrite).toHaveBeenCalledTimes(1)
  })

  it('refreshes for a mutation that only suppresses its toast', async () => {
    // Two unrelated concerns. A silent write is still a write.
    await runMutation({ skipToast: true })
    expect(refreshAfterWrite).toHaveBeenCalledTimes(1)
  })

  it('skips the refresh only when asked in writing', async () => {
    await runMutation({ skipPostWriteRefresh: true })
    expect(refreshAfterWrite).not.toHaveBeenCalled()
  })

  it('still shows an opted-in success toast alongside the refresh', async () => {
    // The refresh runs before the toast's early return, so adding it must not
    // have cost the toast behaviour that was already there.
    await runMutation({ successMessage: 'Saved' })
    expect(showSuccessToast).toHaveBeenCalledWith('Saved')
    expect(refreshAfterWrite).toHaveBeenCalledTimes(1)
  })

  it('passes the client that owns the cache', async () => {
    // The callback closes over a binding assigned after construction; if that
    // ever became undefined the refresh would silently do nothing.
    await runMutation()
    expect(refreshAfterWrite).toHaveBeenCalledWith(queryClient)
  })
})
