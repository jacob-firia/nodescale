// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { VisuallyHidden } from '@mantine/core'

export interface SkeletonRegionProps {
  /** Visually-hidden announcement for assistive tech. Defaults to 'Loading…'. */
  label?: string
  children: React.ReactNode
}

/**
 * The single place skeleton announce-semantics live (the Adrian Roselli
 * pattern): a `role="status"` + `aria-busy` region with a
 * visually-hidden label, wrapping bones that are themselves `aria-hidden`.
 *
 * Used by QueryCard and by standalone widget loading states. Primitives never
 * self-announce, so composing them inside a region cannot nest `role="status"`.
 */
export function SkeletonRegion({
  label = 'Loading…',
  children,
}: SkeletonRegionProps): React.ReactElement {
  return (
    <div role="status" aria-busy="true">
      <VisuallyHidden>{label}</VisuallyHidden>
      {children}
    </div>
  )
}
