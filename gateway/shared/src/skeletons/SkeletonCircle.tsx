// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Skeleton } from '@mantine/core'

/** Circle diameter tokens (rem). Height-only SKELETON_H doesn't cover circles,
 * so avatar/icon sizes live here. md (2.25rem ≈ 36px) matches the StatCard icon. */
const CIRCLE_SIZE = {
  sm: '1.5rem', // 24px
  md: '2.25rem', // 36px
  lg: '3rem', // 48px
} as const

export type SkeletonCircleToken = keyof typeof CIRCLE_SIZE

export interface SkeletonCircleProps {
  /** Diameter token. Defaults to 'md'. */
  token?: SkeletonCircleToken
}

/** Circular bone for avatars/icons — replaces ad-hoc `<Skeleton circle>` usages.
 * Bones only: root is aria-hidden; announce semantics live in SkeletonRegion. */
export function SkeletonCircle({
  token = 'md',
}: SkeletonCircleProps): React.ReactElement {
  const size = CIRCLE_SIZE[token]
  return <Skeleton circle h={size} w={size} aria-hidden="true" />
}
