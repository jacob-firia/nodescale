// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable State Components
 *
 * Two flavors of each state component:
 * - **Body components**: Render just the inner content without any wrapper.
 *   Used inside DataTable's stable component tree to prevent unmounting of
 *   the header/filter UI during state transitions.
 * - **Full components**: Render the body wrapped in the appropriate variant
 *   wrapper (Card/Box) with optional header. For standalone use outside DataTable.
 */

// Body-only components (used inside DataTable's stable tree)
export { DataTableLoadingBody } from './DataTableLoadingBody'
export { DataTableErrorBody } from './DataTableErrorBody'
export { DataTableEmptyBody } from './DataTableEmptyBody'
export { DataTableStaleNotice } from './DataTableStaleNotice'
export type { DataTableStaleNoticeProps } from './DataTableStaleNotice'

// Full wrapped components (standalone use)
export { DataTableLoading } from './DataTableLoading'
export { DataTableError } from './DataTableError'
export { DataTableEmpty } from './DataTableEmpty'

// Types
export type {
  Variant,
  DataTableLoadingBodyProps,
  DataTableErrorBodyProps,
  DataTableEmptyBodyProps,
  DataTableLoadingProps,
  DataTableErrorProps,
  DataTableEmptyProps,
} from './states.types'
