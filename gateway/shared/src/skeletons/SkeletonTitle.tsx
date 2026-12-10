// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Skeleton } from '@mantine/core'
import { SKELETON_H } from '@iot/ui/theme'

export interface SkeletonTitleProps {
  /** Width of the title bar. Defaults to '40%'. */
  width?: string
}

/** A single title-height bone for card/section headings. Bones only. */
export function SkeletonTitle({
  width = '40%',
}: SkeletonTitleProps): React.ReactElement {
  return <Skeleton h={SKELETON_H.title} w={width} aria-hidden="true" />
}
