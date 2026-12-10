// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import React from 'react'
import { renderHook, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { beforeEach, describe, expect, test, vi } from 'vitest'

vi.mock('../lib/api-client', () => ({
  fetchResource: vi.fn(),
  mutateResource: vi.fn(),
}))

import { fetchResource, mutateResource } from '../lib/api-client'
import { useCommandStatus, type Command, type CancelResult } from './use-command-status'

function createWrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

describe('useCommandStatus', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  test('polls GET /commands/{id}', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      commandId: 'abc',
      status: 'in_progress',
      kind: 'identify',
    } as unknown as Command)

    const { result } = renderHook(
      () => useCommandStatus({ commandId: 'abc' }),
      {
        wrapper: createWrapper(),
      }
    )

    await waitFor(() => {
      expect(result.current.command).toBeDefined()
      expect(result.current.command?.status).toBe('in_progress')
    })

    expect(fetchResource).toHaveBeenCalledWith(
      expect.stringContaining('/commands/abc'),
      expect.anything()
    )
  })

  test('cancel calls DELETE /commands/{id}', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      commandId: 'abc',
      status: 'in_progress',
    } as unknown as Command)
    vi.mocked(mutateResource).mockResolvedValue({
      cancelled: true,
      contract: 'soft_tick',
      statusAfter: 'cancelled',
    } as unknown as CancelResult)

    const { result } = renderHook(
      () => useCommandStatus({ commandId: 'abc' }),
      {
        wrapper: createWrapper(),
      }
    )
    await waitFor(() => expect(result.current.command).toBeDefined())

    const cancelResult = await result.current.cancel()

    expect(mutateResource).toHaveBeenCalledWith(
      expect.stringContaining('/commands/abc'),
      'DELETE',
      expect.anything()
    )
    expect(cancelResult.cancelled).toBe(true)
  })

  test('disabled when commandId is null', () => {
    const { result } = renderHook(() => useCommandStatus({ commandId: null }), {
      wrapper: createWrapper(),
    })
    expect(result.current.command).toBeUndefined()
    expect(fetchResource).not.toHaveBeenCalled()
  })

  test('isTerminal is true once command reaches a terminal status', async () => {
    vi.mocked(fetchResource).mockResolvedValue({
      commandId: 'abc',
      status: 'completed',
    } as unknown as Command)

    const { result } = renderHook(
      () => useCommandStatus({ commandId: 'abc' }),
      {
        wrapper: createWrapper(),
      }
    )
    await waitFor(() =>
      expect(result.current.command?.status).toBe('completed')
    )
    expect(result.current.isTerminal).toBe(true)
  })
})
