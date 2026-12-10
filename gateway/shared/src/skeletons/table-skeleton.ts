// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * `TableSkeleton` is the existing `DataTableLoading` wrapper, surfaced under
 * @iot/ui/skeletons so the table loading shape is discoverable alongside the
 * other primitives. It already renders a table-shaped skeleton
 * (rowCount/columnCount, variant 'card'|'panel'|'plain') around
 * DataTableLoadingBody — we do not re-implement it.
 *
 * NOTE: DataTableLoading's bones are NOT `aria-hidden` and it carries no
 * `role="status"`. When using TableSkeleton standalone as a loading state,
 * wrap it in <SkeletonRegion> for the announce semantics. Do NOT add a region
 * inside the table body (that would nest status regions when composed).
 */
export {
  DataTableLoading as TableSkeleton,
  type DataTableLoadingProps as TableSkeletonProps,
} from '../widgets/data-table'
