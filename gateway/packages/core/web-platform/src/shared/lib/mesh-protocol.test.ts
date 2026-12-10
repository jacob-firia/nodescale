// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import { meshLinkStatus } from './mesh-protocol'

describe('meshLinkStatus', () => {
  it('is Up while the border router runs, whether or not nodes answer', () => {
    expect(meshLinkStatus('up')).toBe('up')
    expect(meshLinkStatus('stalled')).toBe('up')
  })

  it('is Down when the border router or the route to the mesh is lost', () => {
    expect(meshLinkStatus('faulted')).toBe('down')
    expect(meshLinkStatus('no_route')).toBe('down')
  })

  it('is Off for a radio that runs no mesh', () => {
    expect(meshLinkStatus('disabled')).toBe('off')
  })
})
