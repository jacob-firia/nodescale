// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Factory for enum-to-visual status config records.
 *
 * Generates lookup helpers (getColor, getLabel, getEntry, labels) from a
 * Record<Key, Entry> and an optional byNumber reverse lookup. Two overloads
 * ensure that getByNumber is only present in the return type when byNumber
 * is provided.
 */

type StatusConfigEntry = { readonly label: string; readonly color: string }

// ─── Return types ───────────────────────────────────────────────

interface StatusConfigBase<K extends string, E extends StatusConfigEntry> {
  /** Original config record (same reference — not a copy). */
  readonly config: Record<K, E>
  /** Get the color for a key. */
  readonly getColor: (key: K) => string
  /** Get the label for a key. */
  readonly getLabel: (key: K) => string
  /** Get the full entry for a key. */
  readonly getEntry: (key: K) => E
  /** Pre-built Record<Key, label string> for convenience. */
  readonly labels: Record<K, string>
  /**
   * Runtime membership check that narrows the type for the caller.
   * Use at system boundaries (untrusted API strings, user input) before
   * calling the strict accessors above.
   */
  readonly hasKey: (key: string) => key is K
  /**
   * Safe label lookup. Returns the mapped label if `key` is a known key,
   * otherwise returns `fallback`. Tolerant of null and undefined.
   */
  readonly getLabelOr: (
    key: string | null | undefined,
    fallback: string
  ) => string
}

interface StatusConfigWithByNumber<
  K extends string,
  E extends StatusConfigEntry,
> extends StatusConfigBase<K, E> {
  /** Firmware integer → key reverse lookup (same reference). */
  readonly byNumber: Record<number, K>
  /** Look up a key by its firmware integer value. Returns undefined for unknown numbers. */
  readonly getByNumber: (num: number) => K | undefined
}

// ─── Overloads ──────────────────────────────────────────────────

export function createStatusConfig<
  K extends string,
  E extends StatusConfigEntry,
>(options: {
  config: Record<K, E>
  byNumber: Record<number, K>
}): StatusConfigWithByNumber<K, E>

export function createStatusConfig<
  K extends string,
  E extends StatusConfigEntry,
>(options: { config: Record<K, E> }): StatusConfigBase<K, E>

// ─── Implementation ─────────────────────────────────────────────

export function createStatusConfig<
  K extends string,
  E extends StatusConfigEntry,
>(options: {
  config: Record<K, E>
  byNumber?: Record<number, K>
}): StatusConfigBase<K, E> | StatusConfigWithByNumber<K, E> {
  const { config, byNumber } = options

  const getColor = (key: K): string => config[key].color
  const getLabel = (key: K): string => config[key].label
  const getEntry = (key: K): E => config[key]

  const hasKey = (key: string): key is K =>
    Object.prototype.hasOwnProperty.call(config, key)

  const getLabelOr = (
    key: string | null | undefined,
    fallback: string
  ): string => (key != null && hasKey(key) ? config[key].label : fallback)

  const labels = Object.fromEntries(
    Object.entries(config).map(([k, v]) => [k, (v as E).label])
  ) as Record<K, string>

  const base: StatusConfigBase<K, E> = {
    config,
    getColor,
    getLabel,
    getEntry,
    labels,
    hasKey,
    getLabelOr,
  }

  if (byNumber) {
    return {
      ...base,
      byNumber,
      getByNumber: (num: number): K | undefined => byNumber[num],
    }
  }

  return base
}
