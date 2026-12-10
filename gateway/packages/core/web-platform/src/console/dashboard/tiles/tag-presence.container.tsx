// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import {
  useAssetTagList,
  useAssetTagTypes,
} from '../../../entities/asset-tag'
import { TagPresenceCard } from './TagPresenceCard'
import { toTagPresenceViewModel } from './tag-presence.vm'

const EMPTY = toTagPresenceViewModel([], [])

/**
 * The tags the dashboard reads: the first 200, one cache for the Asset Tags
 * Present tile and this card.
 */
export const DASHBOARD_TAGS = { page: 1, pageSize: 200 } as const

/**
 * Asset-tag presence card. Tags drive the card; the type catalogue is
 * opportunistic — if it fails, rows fall back to the raw commissioned-type id
 * rather than blanking the card.
 */
export function TagPresenceCardContainer(): ReactElement {
  const tagsQuery = useAssetTagList(DASHBOARD_TAGS)
  const typesQuery = useAssetTagTypes()

  return matchQueryStatus(tagsQuery, {
    pending: () => <TagPresenceCard vm={EMPTY} loading />,
    error: () => <TagPresenceCard vm={EMPTY} />,
    success: page => (
      <TagPresenceCard
        vm={toTagPresenceViewModel(page.items, typesQuery.data?.types ?? [])}
      />
    ),
  })
}
