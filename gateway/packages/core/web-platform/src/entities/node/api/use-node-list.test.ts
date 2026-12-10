// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import {
  NODE_LIST_POLL_MS,
  nodeListQueryOptions,
} from './use-node-list'

describe('nodeListQueryOptions', () => {
  it('polls the list on its cadence', () => {
    const opts = nodeListQueryOptions({ page: 1, pageSize: 25 })
    expect(opts.refetchInterval).toBe(NODE_LIST_POLL_MS)
  })

  it('treats a fetch as fresh for one poll', () => {
    // Without the window a remount or a refocused tab refetches the whole
    // fleet's summaries even when the last poll is a second old.
    const opts = nodeListQueryOptions({ page: 1, pageSize: 25 })
    expect(opts.staleTime).toBe(NODE_LIST_POLL_MS)
  })
})
