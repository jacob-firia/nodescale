// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * FilterPanel Component
 *
 * Config-driven filter panel that renders filters from a FilterConfig.
 * Supports three layout modes:
 * - 'sections': Flat layout with SectionLabel headings per group (for aside panels)
 * - 'accordion': Collapsible Mantine Accordion with active-filter badges (for mobile sheets)
 * - 'flat': Flat layout with text labels, mobile chip variants (for compact mobile sheets)
 */

import { Stack, Accordion, Badge, Button, Text } from '@mantine/core'
import { IconInfoCircle } from '@tabler/icons-react'
import type {
  FilterConfig,
  FilterCounts,
  FilterDefinition,
  FilterGroup,
} from '../../domain/data-table.filter.types'
import { renderFilter } from './RenderFilter'
import { isFilterValueActive } from '../../domain/data-table.utils.rules'
import { SectionLabel } from '../../../../atoms/section-label'
import classes from './FilterPanel.module.css'

interface FilterPanelProps<TFilter extends object> {
  config: FilterConfig<TFilter>
  filters: TFilter
  onFilterChange: (updates: Partial<TFilter>) => void
  onClearFilters?: () => void
  hasFilters?: boolean
  counts?: FilterCounts
  totalCount?: number | undefined
  isLoading?: boolean
  /** 'sections' = flat with section labels, 'accordion' = collapsible groups, 'flat' = flat with text labels (mobile sheets) */
  layout?: 'sections' | 'accordion' | 'flat'
  /** When true, text filters are excluded (rendered separately by parent) */
  excludeTextFilters?: boolean
  className?: string
}

function getGroupActiveCount<TFilter extends object>(
  group: FilterGroup,
  filters: TFilter
): number {
  return group.filterKeys.filter(key =>
    isFilterValueActive(filters[key as keyof TFilter])
  ).length
}

export function FilterPanel<TFilter extends object>({
  config,
  filters,
  onFilterChange,
  onClearFilters,
  hasFilters = false,
  counts = {},
  totalCount,
  isLoading = false,
  layout = 'sections',
  excludeTextFilters = false,
  className,
}: FilterPanelProps<TFilter>): React.ReactElement {
  const nonTextFilters = excludeTextFilters
    ? config.filters.filter(f => f.type !== 'text')
    : config.filters

  const groups = config.groups ?? [
    {
      id: 'filters',
      label: 'Filters',
      filterKeys: nonTextFilters.map(f => f.key),
    },
  ]

  const filterMap = new Map(config.filters.map(f => [f.key, f]))

  const renderGroupFilters = (group: FilterGroup): React.ReactNode => {
    const groupFilters = group.filterKeys
      .map(key => filterMap.get(key))
      .filter((f): f is FilterDefinition => f !== undefined)
      .filter(f => !excludeTextFilters || f.type !== 'text')

    if (groupFilters.length === 0) return null

    return groupFilters.map(def =>
      renderFilter({
        definition: def,
        filters,
        onFilterChange,
        counts,
        totalCount,
        isLoading,
        isMobile: layout === 'accordion' || layout === 'flat',
      })
    )
  }

  if (layout === 'accordion') {
    return (
      <Stack
        gap="md"
        className={`${classes['root']}${className ? ` ${className}` : ''}`}
      >
        <Accordion variant="contained" chevronPosition="left">
          {groups.length > 0 &&
            groups.map(group => {
              const groupFilters = group.filterKeys
                .map(key => filterMap.get(key))
                .filter((f): f is FilterDefinition => f !== undefined)
                .filter(f => !excludeTextFilters || f.type !== 'text')

              if (groupFilters.length === 0) return null

              const activeCount = getGroupActiveCount(group, filters)

              return (
                <Accordion.Item key={group.id} value={group.id}>
                  <Accordion.Control>
                    {group.label}
                    {activeCount > 0 && (
                      <Badge
                        size="sm"
                        ml="xs"
                        color="blue"
                        circle
                        leftSection={<IconInfoCircle size={14} />}
                      >
                        {activeCount}
                      </Badge>
                    )}
                  </Accordion.Control>
                  <Accordion.Panel>
                    <Stack gap="sm">{renderGroupFilters(group)}</Stack>
                  </Accordion.Panel>
                </Accordion.Item>
              )
            })}
        </Accordion>

        {hasFilters && onClearFilters && (
          <Button variant="subtle" fullWidth onClick={onClearFilters}>
            Clear All Filters
          </Button>
        )}
      </Stack>
    )
  }

  if (layout === 'flat') {
    return (
      <Stack
        gap="md"
        className={`${classes['root']}${className ? ` ${className}` : ''}`}
      >
        {groups.length > 0 &&
          groups.map(group => {
            const content = renderGroupFilters(group)
            if (content === null) return null
            return (
              <Stack key={group.id} gap="sm">
                <Text fw={600} size="sm" c="dimmed">
                  {group.label}
                </Text>
                {content}
              </Stack>
            )
          })}
      </Stack>
    )
  }

  // 'sections' layout: flat with SectionLabel headings
  return (
    <Stack
      gap="lg"
      className={`${classes['root']}${className ? ` ${className}` : ''}`}
    >
      {groups.length > 0 &&
        groups.map(group => {
          const content = renderGroupFilters(group)
          if (content === null) return null

          return (
            <Stack key={group.id} gap="xs">
              <SectionLabel>{group.label}</SectionLabel>
              {content}
            </Stack>
          )
        })}

      {hasFilters && onClearFilters && (
        <Button variant="subtle" fullWidth onClick={onClearFilters}>
          Clear All Filters
        </Button>
      )}
    </Stack>
  )
}
