// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Skeleton, Stack } from '@mantine/core'
import { SKELETON_H } from '@iot/ui/theme'

export interface SkeletonTextProps {
  /** Number of text lines. Defaults to 3 (matches InfoCard loading shape). */
  lines?: number
  /** Width of the final, shortened line. Defaults to '70%'. */
  lastLineWidth?: string
}

/** A block of N text-height bones, the last line shortened — the canonical
 * "paragraph is loading" shape. Bones only: root is aria-hidden. */
export function SkeletonText({
  lines = 3,
  lastLineWidth = '70%',
}: SkeletonTextProps): React.ReactElement {
  const safeLines = Math.max(0, lines)
  return (
    <Stack gap="xs" aria-hidden="true">
      {Array.from({ length: safeLines }).map((_, i) => (
        <Skeleton
          key={i}
          h={SKELETON_H.text}
          {...(i === safeLines - 1 ? { w: lastLineWidth } : {})}
        />
      ))}
    </Stack>
  )
}
