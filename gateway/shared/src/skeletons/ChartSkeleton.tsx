// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Skeleton, Stack } from '@mantine/core'
import { SKELETON_H } from '@iot/ui/theme'

export interface ChartSkeletonProps {
  /** Height of the chart-area block — pass a SKELETON_H chart token
   * (chartSm/chart/chartLg) or the chart's own height so the skeleton box
   * matches the rendered chart box exactly (zero CLS). Required. */
  height: string | number
  /** When true, render a short caption bar below the chart block. */
  caption?: boolean
}

/** A chart-area bone sized to a height token, optionally with a caption line —
 * the zero-CLS chart loading shape. Bones only: root is aria-hidden. */
export function ChartSkeleton({
  height,
  caption = false,
}: ChartSkeletonProps): React.ReactElement {
  return (
    <Stack gap="xs" aria-hidden="true">
      <Skeleton h={height} />
      {caption && <Skeleton h={SKELETON_H.textSm} w={120} />}
    </Stack>
  )
}
