// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataTableFiltersCompactMobile Component
 *
 * Compact mobile filter toolbar: an always-visible search input, a row of
 * controls, and a SnapSheet bottom sheet for sort and non-text filters.
 *
 * Activated when `mobileTitle` is passed to DataTable.
 *
 * Search and paging are shown rather than disclosed. Behind buttons sharing
 * one vertical strip, opening either would close the other: narrowing a
 * ninety-four row list would cost two taps before the first keystroke, and
 * reaching page two from the top two more. The strip is the constraint; a
 * lean column set is what pays for spending a second row here.
 */

import {
  Stack,
  Group,
  Box,
  Text,
  ActionIcon,
  Button,
  Badge,
  Chip,
  SegmentedControl,
  Divider,
} from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import {
  IconFilter,
  IconChevronLeft,
  IconChevronRight,
  IconSortAscending,
  IconSortDescending,
  IconRestore,
} from '@tabler/icons-react'
import { SnapSheet } from '../../../../widgets/snap-sheet'
import { useAccentColor } from '../../../../theme/accent-color'
import type {
  FilterConfig,
  FilterCounts,
  FilterDefinition,
  TextFilterDefinition,
} from '../../domain/data-table.filter.types'
import type {
  PaginationState,
  SortConfig,
  SortOption,
} from '../../domain/data-table.types'
import { isFilterValueActive } from '../../domain/data-table.utils.rules'
import { TextFilter } from './components'
import { FilterPanel } from './FilterPanel'

interface DataTableFiltersCompactMobileProps<TFilter extends object> {
  config: FilterConfig<TFilter>
  filters: TFilter
  onFilterChange: (updates: Partial<TFilter>) => void
  onClearFilters: () => void
  hasFilters: boolean
  counts: FilterCounts
  totalCount?: number | undefined
  filteredCount?: number | undefined
  isLoading?: boolean | undefined
  pagination?: PaginationState | undefined
  onPageChange?: ((page: number) => void) | undefined
  sorting?: SortConfig | null | undefined
  onSortChange?: ((sort: SortConfig | null) => void) | undefined
  sortOptions?: SortOption[] | undefined
}

export function DataTableFiltersCompactMobile<TFilter extends object>({
  config,
  filters,
  onFilterChange,
  onClearFilters,
  hasFilters,
  counts,
  totalCount,
  isLoading = false,
  pagination,
  onPageChange,
  sorting,
  onSortChange,
  sortOptions,
}: DataTableFiltersCompactMobileProps<TFilter>) {
  const accent = useAccentColor()
  const [sheetOpen, { open: openSheet, close: closeSheet }] =
    useDisclosure(false)

  // Separate text vs non-text filters
  const textFilters = config.filters.filter(
    (f: FilterDefinition) => f.type === 'text'
  )
  const otherFilters = config.filters.filter(
    (f: FilterDefinition) => f.type !== 'text'
  )

  // Detect active states for icon indicators
  const activeNonTextFilterCount = otherFilters.filter(f =>
    isFilterValueActive(filters[f.key as keyof TFilter])
  ).length

  const hasSortOptions = Boolean(sortOptions && sortOptions.length > 0)
  const hasSortActive = Boolean(sorting?.sortBy)

  const page = pagination?.page ?? 1
  // A list that came back empty reports zero pages, and "1 / 0" is not a
  // readable position — it says the page being viewed does not exist. An empty
  // list is one page with nothing on it; the body's empty state is what says
  // why. Clamping here rather than in the store keeps the fix to the sentence
  // being rendered.
  const totalPages = Math.max(pagination?.totalPages ?? 1, 1)
  const showPagination = Boolean(pagination && onPageChange)
  const showSheetButton = otherFilters.length > 0 || hasSortOptions

  return (
    <Stack gap="xs">
      {/* Search, always on screen. No autofocus: the input does not appear in
          response to a tap, so stealing focus would raise the
          keyboard over a list nobody asked to search. */}
      {textFilters.length > 0 && (
        <Stack gap="xs">
          {textFilters.map(def => (
            <TextFilter
              key={def.key}
              value={filters[def.key as keyof TFilter] as string | undefined}
              onChange={(newValue: string | undefined) => {
                onFilterChange({ [def.key]: newValue } as Partial<TFilter>)
              }}
              definition={def as TextFilterDefinition}
              isLoading={isLoading}
              isMobile
            />
          ))}
        </Stack>
      )}

      {/* Control row: [‹ n/m ›] ......... [filter]. Skipped entirely when it
          would hold neither — a wizard's target picker has no sort, no
          non-text filter and no pager, and an empty 44 px strip there reads as
          a control that failed to load. */}
      {(showPagination || showSheetButton) && (
        <Group
          justify="space-between"
          align="center"
          wrap="nowrap"
          style={{ minHeight: 44 }}
        >
          {/* The pager keeps its row on a single-page list, arrows disabled
            rather than absent: the toolbar's height must not depend on how
            much data came back, or every list jumps as its first page lands
            (the stability suite asserts exactly that). */}
          {showPagination ? (
            <Group gap={4} wrap="nowrap" align="center">
              <ActionIcon
                size={44}
                variant="subtle"
                onClick={() => onPageChange?.(page - 1)}
                disabled={isLoading || page <= 1}
                aria-label="Previous page"
              >
                <IconChevronLeft size={20} />
              </ActionIcon>
              <Group
                gap="xs"
                wrap="nowrap"
                justify="center"
                w={60}
                aria-label="Page number"
              >
                {/* An unsettled query has no page count to state. Rendering
                  `1/0` there would look like a settled "this site has
                  nothing". */}
                {isLoading ? (
                  <Text size="sm" c="dimmed" ff="monospace">
                    —
                  </Text>
                ) : (
                  <>
                    <Text size="sm" c="dimmed" w={20} ta="right" ff="monospace">
                      {page}
                    </Text>
                    <Text size="sm" c="dimmed">
                      /
                    </Text>
                    <Text size="sm" c="dimmed" w={20} ta="left" ff="monospace">
                      {totalPages}
                    </Text>
                  </>
                )}
              </Group>
              <ActionIcon
                size={44}
                variant="subtle"
                onClick={() => onPageChange?.(page + 1)}
                disabled={isLoading || page >= totalPages}
                aria-label="Next page"
              >
                <IconChevronRight size={20} />
              </ActionIcon>
            </Group>
          ) : (
            <Box />
          )}
          <Group gap="xs" wrap="nowrap" align="center">
            {showSheetButton && (
              // Named, with the count of filters set beside its word: a bare
              // number read as a result count, and a badge clipped onto the
              // corner had no label to say what it counted.
              <Button
                size="compact-md"
                h={44}
                miw={116}
                variant="light"
                color={accent}
                leftSection={<IconFilter size={20} />}
                rightSection={
                  activeNonTextFilterCount > 0 ? (
                    <Badge
                      circle
                      size="sm"
                      variant="filled"
                      color={accent}
                      aria-label={`${activeNonTextFilterCount} ${
                        activeNonTextFilterCount === 1 ? 'filter' : 'filters'
                      } on`}
                    >
                      {activeNonTextFilterCount}
                    </Badge>
                  ) : undefined
                }
                onClick={openSheet}
                aria-label={
                  hasSortOptions ? 'Open sort and filters' : 'Open filters'
                }
              >
                Filters
              </Button>
            )}
          </Group>
        </Group>
      )}

      {/* SnapSheet for sort + non-text filters */}
      {showSheetButton && (
        <SnapSheet
          open={sheetOpen}
          onClose={closeSheet}
          detent="content"
          header={
            <Group justify="space-between" align="center" px="md">
              <Text fw={600} size="lg">
                {hasSortOptions && otherFilters.length > 0
                  ? 'Sort & Filters'
                  : hasSortOptions
                    ? 'Sort'
                    : 'Filters'}
              </Text>
            </Group>
          }
          footer={
            <Button
              variant="adaptive"
              fullWidth
              leftSection={<IconRestore size={16} />}
              disabled={!hasFilters && !hasSortActive}
              onClick={() => {
                onClearFilters()
                onSortChange?.(null)
              }}
            >
              Restore Defaults
            </Button>
          }
        >
          {hasSortOptions && (
            <Stack gap="sm" px="md" pb="sm">
              <Text fw={600} size="sm" c="dimmed">
                Sort by
              </Text>
              <Chip.Group
                value={sorting?.sortBy ?? ''}
                onChange={value => {
                  if (!value) {
                    onSortChange?.(null)
                  } else {
                    onSortChange?.({
                      sortBy: value as string,
                      sortOrder: sorting?.sortOrder ?? 'asc',
                    })
                  }
                }}
              >
                <Group gap="xs" wrap="wrap">
                  {sortOptions!.length > 0 &&
                    sortOptions!.map(opt => (
                      <Chip key={opt.value} value={opt.value} size="sm">
                        {opt.label}
                      </Chip>
                    ))}
                </Group>
              </Chip.Group>
              {sorting?.sortBy && (
                <SegmentedControl
                  value={sorting.sortOrder}
                  onChange={value => {
                    onSortChange?.({
                      sortBy: sorting.sortBy,
                      sortOrder: value as 'asc' | 'desc',
                    })
                  }}
                  data={[
                    {
                      value: 'asc',
                      label: (
                        <Group gap="xs" wrap="nowrap" justify="center">
                          <IconSortAscending size={16} />
                          <span>Ascending</span>
                        </Group>
                      ),
                    },
                    {
                      value: 'desc',
                      label: (
                        <Group gap="xs" wrap="nowrap" justify="center">
                          <IconSortDescending size={16} />
                          <span>Descending</span>
                        </Group>
                      ),
                    },
                  ]}
                  size="sm"
                  fullWidth
                />
              )}
              {otherFilters.length > 0 && <Divider />}
            </Stack>
          )}
          {otherFilters.length > 0 && (
            <FilterPanel
              config={config}
              filters={filters}
              onFilterChange={onFilterChange}
              counts={counts}
              totalCount={totalCount}
              isLoading={isLoading}
              layout="flat"
              excludeTextFilters
            />
          )}
        </SnapSheet>
      )}
    </Stack>
  )
}
