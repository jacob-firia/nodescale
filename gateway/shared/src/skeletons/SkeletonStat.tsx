// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Skeleton, Stack } from '@mantine/core'
import { SKELETON_H } from '@iot/ui/theme'
import { SkeletonCircle } from './SkeletonCircle'

export interface SkeletonStatProps {}

/** The StatCard loading shape, extracted as a reusable bone group:
 * a md circle, a large value bar, and a smaller label bar. Bones only —
 * the consumer (SkeletonStatTiles, or StatCard in atom-loading-internals)
 * supplies the BaseCard wrapper. */
export function SkeletonStat(_props: SkeletonStatProps): React.ReactElement {
  return (
    <Stack gap="xs" align="center" aria-hidden="true">
      <SkeletonCircle token="md" />
      <Skeleton h={SKELETON_H.textLg} w="40%" />
      <Skeleton h={SKELETON_H.textSm} w="60%" />
    </Stack>
  )
}
