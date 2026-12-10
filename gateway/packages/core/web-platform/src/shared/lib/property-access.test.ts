// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import { derivePropertyAccess, isWriteDisabledOffline } from './property-access'

describe('derivePropertyAccess', () => {
  it('read_write_nv → isWritable=true, isPersistent=true', () => {
    expect(derivePropertyAccess('read_write_nv')).toEqual({
      isReadable: true,
      isWritable: true,
      isPersistent: true,
      isVolatile: false,
    })
  })

  it('read_write → isWritable=true, isPersistent=false', () => {
    expect(derivePropertyAccess('read_write')).toEqual({
      isReadable: true,
      isWritable: true,
      isPersistent: false,
      isVolatile: false,
    })
  })

  it('read_nv → isWritable=false, isPersistent=true', () => {
    expect(derivePropertyAccess('read_nv')).toEqual({
      isReadable: true,
      isWritable: false,
      isPersistent: true,
      isVolatile: false,
    })
  })

  it('write_nv → isWritable=true, isPersistent=true', () => {
    expect(derivePropertyAccess('write_nv')).toEqual({
      isReadable: false,
      isWritable: true,
      isPersistent: true,
      isVolatile: false,
    })
  })

  it('read → isWritable=false, isPersistent=false', () => {
    expect(derivePropertyAccess('read')).toEqual({
      isReadable: true,
      isWritable: false,
      isPersistent: false,
      isVolatile: false,
    })
  })

  it('write → isWritable=true, isPersistent=false', () => {
    expect(derivePropertyAccess('write')).toEqual({
      isReadable: false,
      isWritable: true,
      isPersistent: false,
      isVolatile: false,
    })
  })

  it('read_vol → isReadable=true, isVolatile=true (heavies fetched on-demand)', () => {
    expect(derivePropertyAccess('read_vol')).toEqual({
      isReadable: true,
      isWritable: false,
      isPersistent: false,
      isVolatile: true,
    })
  })

  it('unknown → all flags false (safe default)', () => {
    expect(derivePropertyAccess('unknown')).toEqual({
      isReadable: false,
      isWritable: false,
      isPersistent: false,
      isVolatile: false,
    })
  })
})

describe('isWriteDisabledOffline', () => {
  it('returns false when device is online (access does not matter)', () => {
    expect(isWriteDisabledOffline('read_write', true)).toBe(false)
    expect(isWriteDisabledOffline('read_write_nv', true)).toBe(false)
  })

  it('returns false offline for RW_NV (persistent — queues for reconnect)', () => {
    expect(isWriteDisabledOffline('read_write_nv', false)).toBe(false)
    expect(isWriteDisabledOffline('write_nv', false)).toBe(false)
  })

  it('returns true offline for RW-only (not persistent — write would drop)', () => {
    expect(isWriteDisabledOffline('read_write', false)).toBe(true)
    expect(isWriteDisabledOffline('write', false)).toBe(true)
  })

  it('returns true offline for read-only (no WRITE bit)', () => {
    expect(isWriteDisabledOffline('read', false)).toBe(true)
  })
})
