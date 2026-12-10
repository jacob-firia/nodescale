// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Center, Skeleton, Stack } from '@mantine/core'
import { SKELETON_H } from '@iot/ui/theme'
import { SkeletonRegion } from './SkeletonRegion'
import { SkeletonTitle } from './SkeletonTitle'

export interface PageSkeletonProps {
  /**
   * Full-viewport centered layout for the pre-shell contexts (auth check,
   * timezone bootstrap). Default `false` = the in-shell route-fallback layout
   * rendered inside the L1 app shell.
   */
  fullViewport?: boolean
  /** Accessible label for the loading region. Defaults to 'Loading'. */
  label?: string
}

/**
 * Generic full-page loading placeholder: a title bar plus two content blocks,
 * announced once via SkeletonRegion. Used for the pre-shell cold start — the
 * auth-guard and timezone-bootstrap splashes (full-viewport) — where the app
 * shell isn't mounted yet and there is genuinely nothing else to show.
 *
 * In-shell route transitions (navigating between pages once the shell is up) do
 * NOT use this: code-split route chunks are prefetched and, on a cold load,
 * surfaced via an overlay route progress bar in the app shell instead of a
 * generic skeleton (route-transition loading work). It matches no specific
 * route, so the two content blocks are generic `chartSm`-height bones rather
 * than a content-mirroring shape.
 */
export function PageSkeleton({
  fullViewport = false,
  label = 'Loading',
}: PageSkeletonProps): React.ReactElement {
  const content = (
    <SkeletonRegion label={label}>
      <Stack gap="md" p="xl" {...(fullViewport ? { w: '100%', maw: 800 } : {})}>
        <SkeletonTitle />
        <Skeleton h={SKELETON_H.chartSm} aria-hidden="true" />
        <Skeleton h={SKELETON_H.chartSm} aria-hidden="true" />
      </Stack>
    </SkeletonRegion>
  )

  if (fullViewport) {
    return <Center h="100vh">{content}</Center>
  }

  return content
}
