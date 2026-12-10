// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * QueryCard — Wraps InfoCard with automatic loading/error/empty state handling.
 *
 * Lives in @iot/ui so the gateway console and a cloud console share one
 * query→card loading wrapper. The name keeps it apart from the data-table
 * DataCard layout slot.
 *
 * Routing is delegated to matchQueryStatus, which implements the
 * sticky-error-flash fix:
 *   - error + no data + refetch in flight  → pending (skeleton)
 *   - error + no data + settled            → error (red Alert)
 *   - error + cached data present          → success (stale data shown, no Alert)
 *
 * The pending branch renders inside SkeletonRegion — the single place skeleton
 * announce-semantics live (role="status" + aria-busy + visually-hidden
 * "Loading…"), so QueryCard carries no inline status region of its own.
 *
 * The skeleton slot accepts either:
 *   - a ReactNode  — preferred: a caller-composed, content-mirroring skeleton
 *                    built from @iot/ui/skeletons primitives (bones only), or
 *   - { height, count } — back-compat shorthand for N equal blocks.
 *
 * Usage:
 *   <QueryCard query={query} title="Fleet Health" skeleton={<SkeletonText lines={4} />}>
 *     {(data) => <HealthChart data={data} />}
 *   </QueryCard>
 */

import { isValidElement, type ReactNode } from 'react'
import { Alert, Skeleton, Stack } from '@mantine/core'
import { IconAlertCircle } from '@tabler/icons-react'
import type { Icon } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { SkeletonRegion, SkeletonText } from '@iot/ui/skeletons'
import { SKELETON_H } from '@iot/ui/theme'
import { matchQueryStatus } from '@iot/ui/shared/lib/match-query-status'
import type { QueryLike } from '@iot/ui/shared/lib/match-query-status'

import { EmptyState } from './EmptyState'

/** Back-compat shorthand: render `count` equal-height skeleton blocks. */
interface SkeletonShorthand {
  /** Height of each skeleton block. Default: SKELETON_H.chartSm. */
  readonly height?: number | string
  /** Number of skeleton blocks to show. Default: 1. */
  readonly count?: number
}

/**
 * Skeleton slot. A ReactNode is preferred (caller composes bones-only
 * primitives); the object form is the back-compat shorthand.
 */
export type QuerySkeleton = ReactNode | SkeletonShorthand

interface EmptyConfig {
  /** Message displayed when data is empty. Default: 'No data available'. */
  readonly message?: string
  /** Icon shown alongside the empty message. Default: IconInbox. */
  readonly icon?: Icon
}

export interface QueryCardProps<TData> {
  /** TanStack Query result (or any object satisfying QueryLike: status/data/error/isFetching). */
  readonly query: QueryLike<TData, Error>
  /** Render prop — receives non-nullable TData when data is available and not empty. */
  readonly children: (data: TData) => ReactNode
  /** Predicate to determine if non-undefined data should be treated as empty. */
  readonly isEmpty?: (data: TData) => boolean
  /** Loading skeleton: a composed ReactNode (preferred) or { height, count } shorthand. */
  readonly skeleton?: QuerySkeleton
  /** Empty state configuration. */
  readonly empty?: EmptyConfig
  /** InfoCard title. */
  readonly title?: string
  /** InfoCard header icon. */
  readonly icon?: Icon
  /** InfoCard header actions (right side of header). */
  readonly actions?: ReactNode
  /** InfoCard subtitle below the title. */
  readonly subtitle?: string
}

/** True when `skeleton` is the { height, count } shorthand rather than a ReactNode. */
function isSkeletonShorthand(
  skeleton: QuerySkeleton
): skeleton is SkeletonShorthand {
  return (
    typeof skeleton === 'object' &&
    skeleton !== null &&
    !isValidElement(skeleton) &&
    ('height' in skeleton || 'count' in skeleton)
  )
}

/** Resolve the skeleton slot to the bones rendered inside SkeletonRegion. */
function renderSkeleton(skeleton: QuerySkeleton): ReactNode {
  if (skeleton === undefined) {
    return <SkeletonText lines={3} />
  }
  if (isSkeletonShorthand(skeleton)) {
    const height = skeleton.height ?? SKELETON_H.chartSm
    const count = skeleton.count ?? 1
    return (
      <Stack gap="sm">
        {Array.from({ length: count }, (_, i) => (
          <Skeleton key={i} h={height} />
        ))}
      </Stack>
    )
  }
  return skeleton
}

export function QueryCard<TData>({
  query,
  children,
  isEmpty,
  skeleton,
  empty,
  title,
  icon,
  actions,
  subtitle,
}: QueryCardProps<TData>): ReactNode {
  const emptyState = (
    <EmptyState
      message={empty?.message ?? 'No data available'}
      {...(empty?.icon !== undefined ? { icon: empty.icon } : {})}
    />
  )

  const body = matchQueryStatus(query, {
    pending: () => <SkeletonRegion>{renderSkeleton(skeleton)}</SkeletonRegion>,
    error: err => (
      <Alert color="red" icon={<IconAlertCircle size={16} />}>
        {err.message || 'Failed to load data'}
      </Alert>
    ),
    // `empty` lets matchQueryStatus route undefined/[]/{items:[]} data to the
    // empty state. Without it, success-with-no-data falls through to
    // children(undefined) and crashes.
    empty: () => emptyState,
    success: data => (isEmpty?.(data) ? emptyState : children(data)),
  })

  // Conditional spreads: under `exactOptionalPropertyTypes` (set in the shared
  // package's tsconfig), passing `title={undefined}` to InfoCard's `title?: string`
  // is a type error. Forward each optional prop only when it is defined — the
  // same pattern InfoCard itself uses for its `p` prop.
  return (
    <InfoCard
      {...(title !== undefined ? { title } : {})}
      {...(icon !== undefined ? { icon } : {})}
      {...(actions !== undefined ? { actions } : {})}
      {...(subtitle !== undefined ? { subtitle } : {})}
    >
      {body}
    </InfoCard>
  )
}
