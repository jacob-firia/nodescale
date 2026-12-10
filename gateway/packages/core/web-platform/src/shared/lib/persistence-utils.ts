// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Utilities for localStorage persistence with support for non-JSON types
 */

import { createJSONStorage, type PersistStorage } from 'zustand/middleware'

/**
 * Metadata tracked with persisted drafts
 */
export interface DraftMetadata {
  savedAt: number
  version: number
}

/**
 * Custom JSON replacer that handles Set, Map, and Date serialization
 */
export function persistReplacer(_key: string, value: unknown): unknown {
  // Handle Set serialization
  if (value instanceof Set) {
    return {
      __type: 'Set',
      values: Array.from(value),
    }
  }

  // Handle Map serialization
  if (value instanceof Map) {
    return {
      __type: 'Map',
      entries: Array.from(value.entries()),
    }
  }

  // Handle Date serialization
  if (value instanceof Date) {
    return {
      __type: 'Date',
      value: value.toISOString(),
    }
  }

  return value
}

/**
 * Custom JSON reviver that reconstructs Set, Map, and Date objects
 */
export function persistReviver(_key: string, value: unknown): unknown {
  if (typeof value === 'object' && value !== null) {
    const obj = value as Record<string, unknown>

    // Reconstruct Set
    if (obj.__type === 'Set' && Array.isArray(obj.values)) {
      return new Set(obj.values)
    }

    // Reconstruct Map
    if (obj.__type === 'Map' && Array.isArray(obj.entries)) {
      return new Map(obj.entries as Array<[unknown, unknown]>)
    }

    // Reconstruct Date
    if (obj.__type === 'Date' && typeof obj.value === 'string') {
      return new Date(obj.value)
    }
  }

  return value
}

/**
 * Creates draft metadata with current timestamp
 */
export function createDraftMetadata(now = Date.now()): DraftMetadata {
  return {
    savedAt: now,
    version: 1,
  }
}

/**
 * Gets age of draft in milliseconds
 * Returns null if metadata is missing
 */
export function getDraftAge(
  metadata?: DraftMetadata,
  now = Date.now()
): number | null {
  if (!metadata?.savedAt) {
    return null
  }
  return now - metadata.savedAt
}

/**
 * Checks if draft is older than maxAgeDays (default: 7 days)
 */
export function isDraftStale(
  metadata?: DraftMetadata,
  maxAgeDays = 7,
  now = Date.now()
): boolean {
  const age = getDraftAge(metadata, now)
  if (age === null) {
    return false
  }
  const maxAgeMs = maxAgeDays * 24 * 60 * 60 * 1000
  return age > maxAgeMs
}

/**
 * Formats the draft save date for display
 * Example: "Mar 10, 2026, 2:30 PM"
 */
export function formatDraftDate(metadata?: DraftMetadata): string {
  if (!metadata?.savedAt) return 'an unknown date'
  return new Date(metadata.savedAt).toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

/**
 * Formats draft age for display
 * Examples: "5 minutes ago", "2 hours ago", "3 days ago"
 */
export function formatDraftAge(
  metadata?: DraftMetadata,
  now = Date.now()
): string {
  const age = getDraftAge(metadata, now)
  if (age === null) {
    return 'unknown time'
  }

  const minutes = Math.floor(age / 60000)
  const hours = Math.floor(age / 3600000)
  const days = Math.floor(age / 86400000)

  if (days > 0) {
    return `${days} day${days === 1 ? '' : 's'} ago`
  }
  if (hours > 0) {
    return `${hours} hour${hours === 1 ? '' : 's'} ago`
  }
  if (minutes > 0) {
    return `${minutes} minute${minutes === 1 ? '' : 's'} ago`
  }
  return 'just now'
}

/**
 * Creates a safe localStorage that falls back to in-memory storage
 * Returns a standard Storage interface
 */
function getSafeStorage(): Storage {
  try {
    const testKey = '__test_storage__'
    localStorage.setItem(testKey, 'test')
    localStorage.removeItem(testKey)
    return localStorage
  } catch {
    console.warn(
      '[Persistence] localStorage unavailable, using memory-only storage'
    )

    // In-memory fallback implementing Storage interface
    const memoryStorage = new Map<string, string>()
    return {
      get length() {
        return memoryStorage.size
      },
      key(index: number): string | null {
        return Array.from(memoryStorage.keys())[index] ?? null
      },
      getItem(name: string): string | null {
        return memoryStorage.get(name) ?? null
      },
      setItem(name: string, value: string): void {
        memoryStorage.set(name, value)
      },
      removeItem(name: string): void {
        memoryStorage.delete(name)
      },
      clear(): void {
        memoryStorage.clear()
      },
    }
  }
}

/**
 * Creates a Zustand-compatible storage using createJSONStorage with custom
 * replacer/reviver for handling Set, Map, and Date serialization.
 *
 * This is the correct way to create custom persistence storage in Zustand v5.
 * The createJSONStorage utility properly handles the serialization contract
 * expected by the persist middleware.
 */
export function createSerializingStorage<T>(): PersistStorage<T> | undefined {
  return createJSONStorage<T>(() => getSafeStorage(), {
    replacer: persistReplacer,
    reviver: persistReviver,
  })
}
