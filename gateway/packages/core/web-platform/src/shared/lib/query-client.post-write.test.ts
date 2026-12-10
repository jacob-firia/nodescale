// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * What every successful write refreshes, through the real client.
 *
 * Nothing pushes device state to the browser: every screen reads it by
 * polling. So after a write, the operator's own screen would otherwise wait
 * out a whole poll interval before showing what they just did — the mode card
 * still reading Auto seconds after they chose Manual, the fleet table beside
 * it disagreeing with the device page. The shared mutation cache closes that
 * window for every write at once, because asking each mutation to remember
 * every surface that shows device state is how surfaces get forgotten.
 *
 * These run the app's own `queryClient` (no module mocks of the refresh), so
 * they hold the wiring as well as the list.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('./toast', () => ({
  showSuccessToast: vi.fn(),
  showErrorToast: vi.fn(),
}))

const { queryClient } = await import('./query-client')
const { resetPostWriteRefresh } = await import('./query/post-write-refresh')
const { deviceKeys } = await import('../../entities/device/api/device.keys')
const { nodeKeys } = await import('../../entities/node/api/node.keys')
const { dashboardKeys } = await import('./dashboard.keys')

async function runMutation(meta?: Record<string, unknown>): Promise<string[]> {
  const spy = vi.spyOn(queryClient, 'invalidateQueries')
  const mutation = queryClient.getMutationCache().build(
    queryClient,
    {
      mutationFn: async () => 'ok',
      ...(meta ? { meta } : {}),
    },
    undefined
  )
  await mutation.execute(undefined)
  const keys = spy.mock.calls.map(([arg]) =>
    JSON.stringify((arg as { queryKey: unknown }).queryKey)
  )
  spy.mockRestore()
  return keys
}

describe('after any successful write', () => {
  beforeEach(() => resetPostWriteRefresh())
  afterEach(() => resetPostWriteRefresh())

  it('refreshes the device view models every device surface renders', async () => {
    expect(await runMutation()).toContain(
      JSON.stringify(deviceKeys.viewModels())
    )
  })

  it('refreshes every node summary list', async () => {
    expect(await runMutation()).toContain(JSON.stringify(nodeKeys.lists()))
  })

  it("refreshes the written device's own reads", async () => {
    // The shared cache cannot tell which device a write named — mutation
    // variables have no common shape — so it refreshes the per-device roots.
    // Only mounted queries refetch, which in practice is the device page the
    // operator wrote from. A pack's own per-device reads are its
    // registration's to add (post-write-refresh.test.ts).
    expect(await runMutation()).toContain(JSON.stringify(nodeKeys.details()))
  })

  it('still refreshes the fleet aggregates', async () => {
    expect(await runMutation()).toContain(
      JSON.stringify(dashboardKeys.statsAll())
    )
  })

  it('refreshes nothing for a write that opted out in writing', async () => {
    expect(await runMutation({ skipPostWriteRefresh: true })).toEqual([])
  })
})
