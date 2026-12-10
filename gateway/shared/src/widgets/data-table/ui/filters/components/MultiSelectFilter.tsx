// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MultiSelectFilter Component
 *
 * Multi-select dropdown filter allowing selection of multiple values.
 */

import { useMemo } from 'react'
import { Chip, Group, MultiSelect } from '@mantine/core'
import type { MultiSelectFilterDefinition } from '../../../domain/data-table.filter.types'

export interface MultiSelectFilterProps {
  /** Current filter values (array of selected values) */
  value: string[] | undefined
  /** Callback when values change */
  onChange: (value: string[] | undefined) => void
  /** Filter definition */
  definition: MultiSelectFilterDefinition
  /** Counts for each option value */
  counts?: Record<string, number> | undefined
  /** Total count (for 'All' option) */
  totalCount?: number | undefined
  /** Whether this is mobile view */
  isMobile?: boolean | undefined
}

/**
 * Multi-select dropdown filter with optional counts displayed in labels.
 *
 * Converts empty arrays to undefined for consistent filter state.
 * Supports searchable and clearable modes.
 */
export function MultiSelectFilter({
  value,
  onChange,
  definition,
  counts,
  isMobile = false,
}: MultiSelectFilterProps) {
  const size = isMobile ? 'md' : 'sm'

  // Build select data with optional counts
  const selectData = useMemo(() => {
    return definition.options.map(option => {
      const optionValue = String(option.value)
      let label = option.label

      if (definition.showCounts && counts) {
        const count = counts[optionValue] ?? 0
        label = `${option.label} (${count})`
      }

      return {
        value: optionValue,
        label,
      }
    })
  }, [definition.options, definition.showCounts, counts])

  // Ensure value is always an array for the MultiSelect component
  const selectValue = useMemo(() => {
    if (!value || !Array.isArray(value)) {
      return []
    }
    return value.map(String)
  }, [value])

  const handleChange = (newValue: string[]) => {
    // Convert empty array to undefined for consistent filter state
    if (!newValue || newValue.length === 0) {
      onChange(undefined)
      return
    }
    onChange(newValue)
  }

  if (isMobile) {
    return (
      <Chip.Group
        multiple
        value={selectValue}
        onChange={vals => {
          handleChange(vals)
        }}
      >
        <Group gap="xs" wrap="wrap">
          {selectData.length > 0 &&
            selectData.map(option => (
              <Chip
                key={option.value}
                value={option.value}
                size="md"
                variant="outline"
              >
                {option.label}
              </Chip>
            ))}
        </Group>
      </Chip.Group>
    )
  }

  return (
    <MultiSelect
      size={size}
      value={selectValue}
      onChange={handleChange}
      data={selectData}
      placeholder={definition.placeholder ?? `Select ${definition.label}...`}
      style={{ width: definition.width ?? 220 }}
      aria-label={definition.label}
      clearable
      searchable
      checkIconPosition="right"
    />
  )
}
