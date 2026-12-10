// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * update-store — tracks an in-flight operator-initiated gateway update on this tab.
 * Runs in the node `unit` project.
 */

import { describe, it, expect, beforeEach } from 'vitest'
import { useUpdateStore } from './update-store'

beforeEach(() => {
  useUpdateStore.setState({ updateInProgress: false })
})

describe('useUpdateStore', () => {
  it('starts with no update in progress', () => {
    expect(useUpdateStore.getState().updateInProgress).toBe(false)
  })

  it('sets and clears updateInProgress', () => {
    useUpdateStore.getState().setUpdateInProgress(true)
    expect(useUpdateStore.getState().updateInProgress).toBe(true)

    useUpdateStore.getState().setUpdateInProgress(false)
    expect(useUpdateStore.getState().updateInProgress).toBe(false)
  })
})
