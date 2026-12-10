// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'

import { nodeKeys } from './node.keys'

describe('the full-fleet node list key', () => {
  it('is not the key of the default page', () => {
    // A request for every row and a request for the first 25 must not share
    // a cache entry, or one map draws the other's truncated list.
    expect(nodeKeys.allOnOnePage()).not.toEqual(nodeKeys.list({}))
  })

  it('sits under the list root, so a write refreshes it', () => {
    const root = nodeKeys.lists()
    expect(nodeKeys.allOnOnePage().slice(0, root.length)).toEqual([...root])
  })
})
