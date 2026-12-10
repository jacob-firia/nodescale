// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * How often alarm counts are read.
 *
 * The counts drive the sidebar alarm badge and the per-device alarm card,
 * whose badge sits beside a most-recent-alarm line read from the alarm list.
 * Polled on different clocks, the two disagree for up to the slower one — a
 * red alarm message under a "Normal" badge. So the counts poll on the alarm
 * lists' 5 s clock. The answer is a few hundred bytes.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook } from '@testing-library/react'

import { fetchResource } from '../../../shared/lib/api-client'
import { alarmKeys } from './alarm.keys'
import { useAlarmCounts } from './alarm-counts.queries'

vi.mock('../../../shared/lib/api-client', () => ({ fetchResource: vi.fn() }))

describe('useAlarmCounts', () => {
  let qc: QueryClient

  beforeEach(() => {
    vi.clearAllMocks()
    qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    vi.mocked(fetchResource).mockResolvedValue({ annunciated: 0 } as never)
  })

  it('polls every 5 seconds, with the alarm lists', async () => {
    const filters = { nodeId: 'N-1' }
    const { result } = renderHook(() => useAlarmCounts({ filters }), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={qc}>{children}</QueryClientProvider>
      ),
    })

    await vi.waitFor(() => expect(result.current.isSuccess).toBe(true))

    const query = qc
      .getQueryCache()
      .find({ queryKey: alarmKeys.countsByFilter(filters) })
    expect(query?.observers[0]?.options.refetchInterval).toBe(5_000)
  })
})
