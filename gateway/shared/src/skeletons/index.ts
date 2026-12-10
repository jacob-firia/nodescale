// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

// Public surface of @iot/ui/skeletons.
// Composed, content-mirroring skeleton primitives (Layer 2).
// Callers express WHAT is loading; dimensions come from SKELETON_H tokens.
// Accessibility lives only in SkeletonRegion; primitives are aria-hidden bones.
export { SkeletonRegion } from './SkeletonRegion'
export type { SkeletonRegionProps } from './SkeletonRegion'
export { SkeletonCircle } from './SkeletonCircle'
export type { SkeletonCircleProps, SkeletonCircleToken } from './SkeletonCircle'
export { SkeletonText } from './SkeletonText'
export type { SkeletonTextProps } from './SkeletonText'
export { SkeletonTitle } from './SkeletonTitle'
export type { SkeletonTitleProps } from './SkeletonTitle'
export { SkeletonStat } from './SkeletonStat'
export type { SkeletonStatProps } from './SkeletonStat'
export { SkeletonStatTiles } from './SkeletonStatTiles'
export type { SkeletonStatTilesProps } from './SkeletonStatTiles'
export { ChartSkeleton } from './ChartSkeleton'
export type { ChartSkeletonProps } from './ChartSkeleton'
export { PageSkeleton } from './PageSkeleton'
export type { PageSkeletonProps } from './PageSkeleton'
export { TableSkeleton } from './table-skeleton'
export type { TableSkeletonProps } from './table-skeleton'
