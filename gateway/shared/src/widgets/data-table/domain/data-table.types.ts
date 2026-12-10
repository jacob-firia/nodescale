// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTable Type Definitions
 *
 * Types for the paginated DataTable component.
 */

import type { CellContext, HeaderContext } from '@tanstack/react-table'
import type { FilterConfig } from './data-table.filter.types'
import type { TableDensity } from './data-table.density.constants'

type Spacing = 'xs' | 'sm' | 'md' | 'lg' | 'xl' | (string & {}) | number

/** Reuse sort config from DataGrid pattern */
export interface SortConfig {
  sortBy: string
  sortOrder: 'asc' | 'desc'
}

/** Sort option for mobile sort UI */
export interface SortOption {
  value: string
  label: string
}

/** Base column properties for mobile support */
interface DataTableColumnExtras<T> {
  /** Whether to show this column in mobile card view (default: true) */
  showInCard?: boolean
  /** Custom renderer for mobile card view */
  cardCell?: (row: T) => React.ReactNode
  /** Column header label for mobile card */
  cardLabel?: string
  /** Numeric column - applies tabular-nums and right alignment */
  numeric?: boolean
  /** How to display null/undefined values. 'dash' renders a styled em dash. */
  nullDisplay?: 'dash'
  /** Truncate text with ellipsis and show full value on hover tooltip */
  truncate?: boolean
  /** How the column takes its width in the desktop table.
   *  - unset: exactly `size` pixels; content wider than that is cut.
   *  - 'content': as wide as its content on one line, so a pill or a short
   *    value is never cut; `size`, if given, is the least it takes.
   *  - 'fill': a share of the width the other columns leave, up to its
   *    content on one line; fill columns share by how much they hold, and
   *    shrink, ending in an ellipsis, so the table never grows wider than its
   *    container. Pair it with `truncate` for a tooltip with the full text.
   *    `size` is ignored.
   */
  fit?: 'content' | 'fill'
  /** Column priority for responsive hiding on tablet
   *  - essential: Always visible (default)
   *  - high: Visible on tablet and desktop
   *  - medium: Hidden on tablet, visible on desktop
   *  - low: Desktop only
   */
  priority?: 'essential' | 'high' | 'medium' | 'low'
  /** On a tablet, the column's header and cells wrap onto lines rather than
   *  ending in an ellipsis, so a name or message reads whole in the narrower
   *  table. Desktop is unchanged. */
  tabletWrap?: boolean
  /** On a tablet, the cell drawn instead of `cell`: a shorter form of the
   *  value, such as a time without its year, where the table has less room. */
  tabletCell?: (row: T) => React.ReactNode
}

/** Accessor column with key */
interface AccessorColumnDef<
  T,
  TValue = unknown,
> extends DataTableColumnExtras<T> {
  accessorKey: keyof T & string
  id?: string
  header?: string | ((context: HeaderContext<T, TValue>) => React.ReactNode)
  cell?: (context: CellContext<T, TValue>) => React.ReactNode
  enableSorting?: boolean
  /** Column width in pixels in the desktop table; `fit` says how it applies */
  size?: number
}

/** Display column (no accessor) */
interface DisplayColumnDef<T> extends DataTableColumnExtras<T> {
  id: string
  accessorKey?: never
  header?: string | ((context: HeaderContext<T, unknown>) => React.ReactNode)
  cell?: (context: CellContext<T, unknown>) => React.ReactNode
  enableSorting?: boolean
  /** Column width in pixels in the desktop table; `fit` says how it applies */
  size?: number
}

/** Extended column definition with mobile support */
export type DataTableColumn<T> = AccessorColumnDef<T> | DisplayColumnDef<T>

/** Pagination state */
export interface PaginationState {
  page: number
  pageSize: number
  totalItems: number
  totalPages: number
}

/** Row action definition */
export interface RowAction<T> {
  id: string
  icon: React.ComponentType<{ className?: string; size?: number | string }>
  label: string
  onClick: (row: T) => void
  hidden?: (row: T) => boolean
  disabled?: (row: T) => boolean
  variant?: 'default' | 'danger'
}

/** Context passed to custom renderCard function */
export interface RenderCardContext {
  isSelected: boolean
  onToggleSelect: () => void
  rowId: string
}

/** Configuration for infinite scroll mode */
export interface InfiniteScrollConfig {
  /** Whether infinite scroll is enabled */
  enabled: boolean
  /** Callback to load more data */
  onLoadMore: () => void
  /** Whether more data is available */
  hasMore: boolean
  /** Whether currently fetching more */
  isLoadingMore: boolean
  /** Estimated card height for virtualization (default: 120) */
  estimatedCardHeight?: number
  /** Distance from bottom to trigger load more (default: 200) */
  loadMoreThreshold?: number
}

/**
 * DataTable component props
 *
 * @typeParam T - The data row type
 * @typeParam TFilter - The filter object type (defaults to Record<string, unknown>)
 *
 * @example
 * ```tsx
 * // Without filters
 * <DataTable<Device> data={devices} columns={columns} {...props} />
 *
 * // With typed filters
 * <DataTable<Device, NodeFilters>
 *   data={devices}
 *   columns={columns}
 *   filterConfig={assetFilterConfig}
 *   filters={filters}
 *   onFiltersChange={handleFiltersChange}
 *   {...props}
 * />
 * ```
 */
export interface DataTableProps<T, TFilter extends object = object> {
  /** Data to display */
  data: T[]
  /** Column definitions */
  columns: DataTableColumn<T>[]
  /** Function to get unique row ID */
  getRowId: (row: T) => string
  /** Pagination state */
  pagination: PaginationState
  /** Callback when page changes */
  onPageChange: (page: number) => void
  /** Callback when page size changes */
  onPageSizeChange: (size: number) => void
  /** Available page size options */
  pageSizeOptions?: number[]
  /** Current sort configuration */
  sorting?: SortConfig | null
  /** Callback when sort changes */
  onSortChange?: (sort: SortConfig | null) => void
  /** Available sort options for mobile sort UI */
  sortOptions?: SortOption[]
  // ========== Selection Props ==========

  /**
   * Selection mode:
   * - 'multi': Checkboxes, select-all, Set<string> API (default when selectable=true)
   * - 'single': Radio buttons, no select-all, single-ID API
   */
  selectionMode?: 'single' | 'multi'

  /** Enable row selection (shorthand for selectionMode='multi') */
  selectable?: boolean

  /** Currently selected row IDs (multi-select mode) */
  selectedIds?: Set<string>

  /** Callback when selection changes (multi-select mode) */
  onSelectionChange?: (ids: Set<string>) => void

  /** Currently selected row ID (single-select mode) */
  selectedId?: string | null

  /** Callback when selected row changes (single-select mode) */
  onSelectedIdChange?: (id: string | null) => void
  /** Row actions (edit, delete, etc.) */
  actions?: RowAction<T>[]
  /** Loading state */
  isLoading?: boolean
  /** Whether a background fetch is in progress (data may be stale) */
  isFetching?: boolean
  /**
   * Whether the query still has no answer — no data and no error. Distinct from
   * `isLoading`, which requires a fetch to be actively running: a cancelled
   * in-flight fetch leaves a query pending, idle, and empty all at once.
   */
  isPending?: boolean
  /**
   * Set this when `renderCard` output contains its own interactive controls
   * (a per-row Identify, a toggle, a menu). The mobile row then keeps its tap
   * affordance but stops claiming `role="button"`, because a control nested in a
   * `role="button"` is invalid (axe `nested-interactive`) and the row's
   * subtree-computed name would swallow the control's label.
   *
   * The card must then expose its own named, focusable control so keyboard users
   * can still open the row — `DeviceListCard`'s `onNameActivate` does this.
   */
  cardOwnsControls?: boolean
  /** Error state */
  error?: Error | null
  /** Message to show when data is empty: a sentence, or lines of copy */
  emptyMessage?: React.ReactNode
  /** Type of empty state ('no-data' | 'no-results') - affects icon and default messaging */
  emptyType?: 'no-data' | 'no-results'
  /** Custom title for empty state */
  emptyTitle?: string
  /** Optional retry action for empty state */
  onEmptyRetry?: () => void
  /** Optional action button label for empty state */
  emptyActionLabel?: string
  /** Optional action button callback for empty state */
  onEmptyAction?: () => void
  /** Retry callback for error state */
  onErrorRetry?: () => void
  /** Callback when a row is clicked */
  onRowClick?: (row: T) => void
  /** Additional CSS classes */
  className?: string
  /** Visual variant:
   * - 'card': Wraps in bordered card (bg-base-100)
   * - 'panel': Full-height panel with bg-base-200 background (like alarms page)
   * - 'plain': No wrapper
   */
  variant?: 'card' | 'panel' | 'plain'
  /** Custom mobile card renderer. When provided, replaces the default column-based card layout.
   * The card wrapper (shadow, selection ring, click handling) is still handled by DataTableMobile.
   */
  renderCard?: (row: T, context: RenderCardContext) => React.ReactNode
  /** Optional header/toolbar content displayed at top of table */
  headerContent?: React.ReactNode
  /** Extra controls rendered inline in the desktop filter toolbar row,
   *  after the filter controls and before the result count. Desktop only —
   *  the mobile filter layouts ignore it, so mobile consumers keep placing
   *  such controls outside the table. Requires filterConfig (the slot lives
   *  in the filter toolbar). Style to match the toolbar's sm-sized controls. */
  headerActions?: React.ReactNode
  /** Whether to show header section (default: true when headerContent provided) */
  showHeader?: boolean
  /** Header padding (default: 'md') */
  headerPadding?: Spacing

  // ========== Declarative Filter Props ==========

  /** Filter configuration for declarative filtering system */
  filterConfig?: FilterConfig<TFilter>
  /** Current filter values (used with filterConfig) */
  filters?: TFilter
  /** Callback when filters change (used with filterConfig) */
  onFiltersChange?: (updates: Partial<TFilter>) => void
  /** Callback to clear all filters (used with filterConfig) */
  onClearFilters?: () => void
  /** Total count of unfiltered data (used for filter result display) */
  totalCount?: number
  /** Server-provided filter counts (bypasses client-side computation) */
  serverFilterCounts?: Record<string, Record<string, number>>
  /** When true, mobile filters render as a compact icon-button toolbar instead of inline inputs. */
  mobileTitle?: boolean
  /** Compact title rendered in the mobile prefix zone (collapsible on scroll).
   *  Auto-enables mobileTitle mode when set. For complex prefix content
   *  (e.g. wizard nav bar), use mobileHeaderPrefix instead. */
  mobilePrefixTitle?: string
  /** Custom content rendered above the mobile filter bar inside the floating header.
   *  Accepts any ReactNode — the consumer owns the layout entirely.
   *  Only rendered on mobile when mobileTitle is set. */
  mobileHeaderPrefix?: React.ReactNode
  /** When true, the prefix zone stays pinned instead of collapsing on scroll.
   *  Only applies when mobileHeaderPrefix is set. */
  stickyPrefix?: boolean
  /** Controls how the prefix zone collapses on scroll:
   *  - `'top-only'`: only visible when scrolled to the very top.
   *  - `'direction'` (default): hides on scroll-down, reappears on scroll-up anywhere in the list. */
  prefixMode?: 'top-only' | 'direction'

  // ========== Layout Toggle Props ==========

  /** Current layout mode ('table' or 'card') */
  layout?: 'table' | 'card'
  /** Callback when layout changes */
  onLayoutChange?: (layout: 'table' | 'card') => void
  /** Whether to show layout toggle buttons in filter header */
  showLayoutToggle?: boolean

  // ========== Density Props ==========

  /** Row density level (default: 'standard') */
  density?: TableDensity
  /** Callback when density changes (controlled mode) */
  onDensityChange?: (density: TableDensity) => void
  /** The table has a tablet's width on a desktop, as when a detail panel sits
   *  beside it: its `tabletWrap` columns break their cells onto lines rather
   *  than ending in an ellipsis. Headers and cells are otherwise the
   *  desktop's. */
  narrow?: boolean

  // ========== Infinite Scroll Props ==========

  /** Infinite scroll config. When enabled on mobile, replaces pagination. */
  infiniteScroll?: InfiniteScrollConfig

  // ========== Active Row Highlight ==========

  /** ID of the currently active row (highlighted without checkbox selection) */
  activeRowId?: string | null

  // ========== Cross-Page Selection ==========

  /** All selectable row IDs across all pages (for cross-page select-all).
   *  When provided, the mobile compact toolbar shows a checkbox that toggles
   *  selection of all these IDs, not just the current page. */
  allSelectableIds?: string[]
}
