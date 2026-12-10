// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Asset-tag presence view model — the console dashboard's tag card. Sources:
 * `GET /asset-tags` (AssetTagSummary list) and `GET /asset-tags/types` (for
 * human type names). Asset tags are a core capability, not a pack entity.
 * Pure and unit-testable.
 */

import type {
  AssetTagSummary,
  AssetTagTypeInfo,
} from '../../../shared/api/generated/types.gen'
import type { Tone } from '../../ui/tones'

/** The tag/type fields this card reads. */
type TagInput = Pick<
  AssetTagSummary,
  'freshness' | 'commissionedType' | 'label' | 'mac' | 'observingNodeCount'
>
type TagTypeInput = Pick<AssetTagTypeInfo, 'id' | 'displayName'>

export interface TagRowVm {
  readonly id: string
  readonly name: string
  readonly typeLabel: string | null
  readonly freshnessLabel: string
  readonly tone: Tone
  readonly observedByLabel: string
}

export interface TagPresenceViewModel {
  readonly isEmpty: boolean
  readonly presentCount: number
  readonly totalCount: number
  readonly summaryLabel: string
  readonly rows: readonly TagRowVm[]
  /** Tags left out of `rows` (the card links to the full list), or 0. */
  readonly moreCount: number
}

const FRESHNESS: Record<string, { label: string; tone: Tone; rank: number }> = {
  live: { label: 'Live', tone: 'normal', rank: 0 },
  recent: { label: 'Recent', tone: 'normal', rank: 1 },
  stale: { label: 'Stale', tone: 'warning', rank: 2 },
  lost: { label: 'Lost', tone: 'neutral', rank: 3 },
}

const PRESENT = new Set(['live', 'recent'])
/** Up to this many tags, the card lists every one; over it, it lists
 * `MAX_ROWS - 1` and a "+n more" count in the last place. */
const MAX_ROWS = 6

/** Names in reading order, numbers by value: "Forklift 2" before "Forklift 10". */
const BY_NAME = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: 'base',
})

/** Last 8 hex chars of a MAC, upper-cased — a readable fallback name. */
function shortMac(mac: string): string {
  const compact = mac.replace(/[^0-9a-fA-F]/g, '')
  return (compact.length > 8 ? compact.slice(-8) : compact).toUpperCase()
}

export function toTagPresenceViewModel(
  tags: readonly TagInput[],
  types: readonly TagTypeInput[]
): TagPresenceViewModel {
  const typeNames = new Map(types.map(t => [t.id, t.displayName]))
  const rankOf = (t: TagInput): number => FRESHNESS[t.freshness]?.rank ?? 4

  const nameOf = (
    tag: TagInput
  ): { name: string; typeLabel: string | null } => {
    const typeLabel = tag.commissionedType
      ? (typeNames.get(tag.commissionedType) ?? tag.commissionedType)
      : null
    return {
      name: tag.label?.trim() || typeLabel || shortMac(tag.mac),
      typeLabel,
    }
  }

  // Present (live/recent) first, then by freshness rank, then by name, so the
  // order holds from one load to the next.
  const shown = tags.length <= MAX_ROWS ? tags.length : MAX_ROWS - 1
  const rows: TagRowVm[] = [...tags]
    .sort(
      (a, b) =>
        rankOf(a) - rankOf(b) ||
        BY_NAME.compare(nameOf(a).name, nameOf(b).name) ||
        a.mac.localeCompare(b.mac)
    )
    .slice(0, shown)
    .map(tag => {
      const fresh = FRESHNESS[tag.freshness] ?? {
        label: 'Unknown',
        tone: 'neutral' as Tone,
        rank: 4,
      }
      const { name, typeLabel } = nameOf(tag)
      const n = tag.observingNodeCount
      return {
        id: tag.mac,
        name,
        typeLabel,
        freshnessLabel: fresh.label,
        tone: fresh.tone,
        observedByLabel: `${n} node${n === 1 ? '' : 's'}`,
      }
    })

  const presentCount = tags.filter(t => PRESENT.has(t.freshness)).length
  const total = tags.length
  const summaryLabel =
    total === 0 ? 'No tags tracked' : `${presentCount} of ${total} present`

  return {
    isEmpty: total === 0,
    presentCount,
    totalCount: total,
    summaryLabel,
    rows,
    moreCount: total - rows.length,
  }
}
