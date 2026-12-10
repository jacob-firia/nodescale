// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'
import {
  persistReplacer,
  persistReviver,
  createDraftMetadata,
  getDraftAge,
  isDraftStale,
  formatDraftAge,
} from './persistence-utils'

const NOW = 1_700_000_000_000 // fixed epoch for deterministic tests

// ============================================================================
// persistReplacer
// ============================================================================

describe('persistReplacer', () => {
  it('serializes Set to {__type, values}', () => {
    const set = new Set([1, 2, 3])
    const result = persistReplacer('', set)
    expect(result).toEqual({ __type: 'Set', values: [1, 2, 3] })
  })

  it('serializes Map to {__type, entries}', () => {
    const map = new Map([['a', 1], ['b', 2]])
    const result = persistReplacer('', map)
    expect(result).toEqual({ __type: 'Map', entries: [['a', 1], ['b', 2]] })
  })

  it('serializes Date to {__type, value}', () => {
    const date = new Date('2024-01-01T00:00:00Z')
    const result = persistReplacer('', date)
    expect(result).toEqual({ __type: 'Date', value: '2024-01-01T00:00:00.000Z' })
  })

  it('passes through primitive values unchanged', () => {
    expect(persistReplacer('', 42)).toBe(42)
    expect(persistReplacer('', 'hello')).toBe('hello')
    expect(persistReplacer('', null)).toBe(null)
    expect(persistReplacer('', true)).toBe(true)
  })

  it('passes through plain objects unchanged', () => {
    const obj = { foo: 'bar' }
    expect(persistReplacer('', obj)).toBe(obj)
  })
})

// ============================================================================
// persistReviver
// ============================================================================

describe('persistReviver', () => {
  it('reconstructs Set from {__type: Set, values}', () => {
    const serialized = { __type: 'Set', values: [1, 2, 3] }
    const result = persistReviver('', serialized)
    expect(result).toBeInstanceOf(Set)
    expect(result).toEqual(new Set([1, 2, 3]))
  })

  it('reconstructs Map from {__type: Map, entries}', () => {
    const serialized = { __type: 'Map', entries: [['a', 1], ['b', 2]] }
    const result = persistReviver('', serialized)
    expect(result).toBeInstanceOf(Map)
    expect((result as Map<string, number>).get('a')).toBe(1)
  })

  it('reconstructs Date from {__type: Date, value}', () => {
    const serialized = { __type: 'Date', value: '2024-01-01T00:00:00.000Z' }
    const result = persistReviver('', serialized)
    expect(result).toBeInstanceOf(Date)
    expect((result as Date).toISOString()).toBe('2024-01-01T00:00:00.000Z')
  })

  it('passes through plain objects without __type', () => {
    const obj = { foo: 'bar' }
    expect(persistReviver('', obj)).toEqual(obj)
  })

  it('passes through primitives unchanged', () => {
    expect(persistReviver('', 42)).toBe(42)
    expect(persistReviver('', 'hello')).toBe('hello')
    expect(persistReviver('', null)).toBe(null)
  })
})

// ============================================================================
// createDraftMetadata
// ============================================================================

describe('createDraftMetadata', () => {
  it('returns metadata with the provided now value', () => {
    const meta = createDraftMetadata(NOW)
    expect(meta.savedAt).toBe(NOW)
    expect(meta.version).toBe(1)
  })
})

// ============================================================================
// getDraftAge
// ============================================================================

describe('getDraftAge', () => {
  it('returns null when metadata is undefined', () => {
    expect(getDraftAge(undefined, NOW)).toBeNull()
  })

  it('returns null when metadata has no savedAt', () => {
    expect(getDraftAge({ savedAt: 0, version: 1 }, NOW)).toBeNull()
  })

  it('returns age in milliseconds', () => {
    const meta = { savedAt: NOW - 5000, version: 1 }
    expect(getDraftAge(meta, NOW)).toBe(5000)
  })
})

// ============================================================================
// isDraftStale
// ============================================================================

describe('isDraftStale', () => {
  it('returns false when metadata is missing', () => {
    expect(isDraftStale(undefined, 7, NOW)).toBe(false)
  })

  it('returns false for fresh draft (< maxAgeDays old)', () => {
    const meta = { savedAt: NOW - 1000, version: 1 }
    expect(isDraftStale(meta, 7, NOW)).toBe(false)
  })

  it('returns true when draft exceeds maxAgeDays', () => {
    const eightDaysAgo = NOW - 8 * 24 * 60 * 60 * 1000
    const meta = { savedAt: eightDaysAgo, version: 1 }
    expect(isDraftStale(meta, 7, NOW)).toBe(true)
  })

  it('respects custom maxAgeDays', () => {
    const twoDaysAgo = NOW - 2 * 24 * 60 * 60 * 1000
    const meta = { savedAt: twoDaysAgo, version: 1 }
    expect(isDraftStale(meta, 1, NOW)).toBe(true)
    expect(isDraftStale(meta, 3, NOW)).toBe(false)
  })
})

// ============================================================================
// formatDraftAge
// ============================================================================

describe('formatDraftAge', () => {
  it('returns "unknown time" when metadata is missing', () => {
    expect(formatDraftAge(undefined, NOW)).toBe('unknown time')
  })

  it('returns "just now" for very recent drafts', () => {
    const meta = { savedAt: NOW - 30_000, version: 1 } // 30s ago
    expect(formatDraftAge(meta, NOW)).toBe('just now')
  })

  it('returns minutes ago for drafts < 1 hour old', () => {
    const meta = { savedAt: NOW - 5 * 60_000, version: 1 } // 5 minutes ago
    expect(formatDraftAge(meta, NOW)).toBe('5 minutes ago')
  })

  it('uses singular "minute" for exactly 1 minute', () => {
    const meta = { savedAt: NOW - 60_000, version: 1 }
    expect(formatDraftAge(meta, NOW)).toBe('1 minute ago')
  })

  it('returns hours ago for drafts < 1 day old', () => {
    const meta = { savedAt: NOW - 3 * 3_600_000, version: 1 } // 3 hours ago
    expect(formatDraftAge(meta, NOW)).toBe('3 hours ago')
  })

  it('uses singular "hour" for exactly 1 hour', () => {
    const meta = { savedAt: NOW - 3_600_000, version: 1 }
    expect(formatDraftAge(meta, NOW)).toBe('1 hour ago')
  })

  it('returns days ago for drafts >= 1 day old', () => {
    const meta = { savedAt: NOW - 2 * 86_400_000, version: 1 } // 2 days ago
    expect(formatDraftAge(meta, NOW)).toBe('2 days ago')
  })

  it('uses singular "day" for exactly 1 day', () => {
    const meta = { savedAt: NOW - 86_400_000, version: 1 }
    expect(formatDraftAge(meta, NOW)).toBe('1 day ago')
  })
})
