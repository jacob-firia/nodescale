// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { SimpleGrid, type SimpleGridProps } from '@mantine/core'
import { BaseCard } from '../atoms/base-card'
import { SkeletonStat } from './SkeletonStat'

export interface SkeletonStatTilesProps {
  /** Number of tiles. Defaults to 4. */
  count?: number
  /** Grid columns — MUST mirror the loaded grid so count/columns match (no CLS).
   * Defaults to { base: 2, lg: 4 }. */
  cols?: SimpleGridProps['cols']
}

/** A responsive grid of BaseCard-wrapped stat skeletons — the canonical
 * "KPI tile row is loading" shape. Replaces per-app duplicated KPI skeletons. */
export function SkeletonStatTiles({
  count = 4,
  cols = { base: 2, lg: 4 },
}: SkeletonStatTilesProps): React.ReactElement {
  const safeCount = Math.max(0, count)
  return (
    <SimpleGrid cols={cols} spacing="lg" aria-hidden="true">
      {Array.from({ length: safeCount }).map((_, i) => (
        <BaseCard key={i}>
          <SkeletonStat />
        </BaseCard>
      ))}
    </SimpleGrid>
  )
}
