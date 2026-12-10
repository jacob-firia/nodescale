// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import React from 'react'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, test, vi } from 'vitest'

vi.mock('../lib/api-client', () => ({
  fetchResource: vi.fn(),
}))

import { fetchResource } from '../lib/api-client'
import { useCommandEvents } from './use-command-events'

/**
 * The page shape `useCommandEvents` reads back out of `fetchResource`. Declared
 * here rather than imported because the hook consumes the generated response
 * type structurally; these fakes carry only the fields each test asserts on.
 */
type CommandEventsPage = {
  items: ReadonlyArray<{ eventId: string; eventKind: string }>
  totalCount: number
  hasMore: boolean
}

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

describe('useCommandEvents', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  test('polls GET /commands/{id}/events', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      items: [{ eventId: 'evt-1', eventKind: 'command_issued' }],
      totalCount: 1,
      hasMore: false,
    } as unknown as CommandEventsPage)

    const { result } = renderHook(
      () => useCommandEvents({ commandId: 'abc' }),
      { wrapper: createWrapper() }
    )

    await waitFor(() => {
      expect(result.current.events.length).toBe(1)
    })

    expect(fetchResource).toHaveBeenCalledWith(
      expect.stringContaining('/commands/abc/events'),
      expect.anything()
    )
  })

  test('returns empty events when commandId is null', () => {
    const { result } = renderHook(() => useCommandEvents({ commandId: null }), {
      wrapper: createWrapper(),
    })
    expect(result.current.events).toEqual([])
    expect(fetchResource).not.toHaveBeenCalled()
  })

  test('exposes hasMore from response', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      items: [],
      totalCount: 600,
      hasMore: true,
    } as unknown as CommandEventsPage)

    const { result } = renderHook(
      () => useCommandEvents({ commandId: 'abc' }),
      { wrapper: createWrapper() }
    )

    await waitFor(() => {
      expect(result.current.hasMore).toBe(true)
    })
  })

  test('does not poll when isTerminal is true', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      items: [],
      totalCount: 0,
      hasMore: false,
    } as unknown as CommandEventsPage)

    renderHook(() => useCommandEvents({ commandId: 'abc', isTerminal: true }), {
      wrapper: createWrapper(),
    })

    // Initial fetch still fires; subsequent interval polling is disabled
    await waitFor(() => expect(fetchResource).toHaveBeenCalledTimes(1))
  })
})
