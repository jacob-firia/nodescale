// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SelectFilter Component
 *
 * Dropdown select filter with optional count badges in labels.
 */

import { useMemo } from 'react'
import { Chip, Group, Select } from '@mantine/core'
import type { SelectFilterDefinition } from '../../../domain/data-table.filter.types'

export interface SelectFilterProps {
  /** Current filter value */
  value: unknown
  /** Callback when value changes */
  onChange: (value: unknown) => void
  /** Filter definition */
  definition: SelectFilterDefinition
  /** Counts for each option value */
  counts?: Record<string, number> | undefined
  /** Total count (for 'All' option) */
  totalCount?: number | undefined
  /** Whether this is mobile view */
  isMobile?: boolean | undefined
}

/**
 * Dropdown select filter with optional counts displayed in labels.
 */
export function SelectFilter({
  value,
  onChange,
  definition,
  counts,
  totalCount,
  isMobile = false,
}: SelectFilterProps) {
  const size = isMobile ? 'md' : 'sm'

  // Build select data with optional counts
  const selectData = useMemo(() => {
    return definition.options.map(option => {
      const optionValue = option.value
      const isAllOption =
        optionValue === undefined || optionValue === null || optionValue === ''

      let label = option.label

      if (definition.showCounts) {
        if (isAllOption && totalCount !== undefined) {
          label = `${option.label} (${totalCount})`
        } else if (!isAllOption && counts) {
          const count = counts[String(optionValue)] ?? 0
          label = `${option.label} (${count})`
        }
      }

      return {
        value: isAllOption ? '' : String(optionValue),
        label,
      }
    })
  }, [definition.options, definition.showCounts, counts, totalCount])

  // Convert current value to string for Select component
  const selectValue = useMemo(() => {
    if (value === undefined || value === null) {
      return ''
    }
    return String(value)
  }, [value])

  const handleChange = (newValue: string | null) => {
    if (!newValue) {
      onChange(undefined)
      return
    }

    // Find the original option to get the correctly typed value
    const option = definition.options.find(opt => {
      if (opt.value === undefined || opt.value === null || opt.value === '') {
        return newValue === ''
      }
      return String(opt.value) === newValue
    })

    if (option) {
      const optionValue = option.value
      if (optionValue === '' || optionValue === null) {
        onChange(undefined)
      } else {
        onChange(optionValue)
      }
    } else {
      onChange(undefined)
    }
  }

  if (isMobile) {
    return (
      <Chip.Group
        multiple={false}
        value={selectValue || '__all__'}
        onChange={val => {
          if (val === '__all__') {
            onChange(undefined)
          } else {
            handleChange(val)
          }
        }}
      >
        <Group gap="xs" wrap="wrap">
          {selectData.length > 0 &&
            selectData.map(option => (
              <Chip
                key={option.value || '__all__'}
                value={option.value || '__all__'}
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
    <Select
      size={size}
      value={selectValue}
      onChange={handleChange}
      data={selectData}
      style={{ width: definition.width ?? 180 }}
      aria-label={definition.label}
    />
  )
}
