// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * TextFilter Component
 *
 * Debounced text input filter with loading spinner and clear button.
 */

import { useState, useEffect, forwardRef } from 'react'
import { TextInput, ActionIcon, Loader } from '@mantine/core'
import { useDebouncedCallback } from '@mantine/hooks'
import { IconSearch, IconX } from '@tabler/icons-react'
import type { TextFilterDefinition } from '../../../domain/data-table.filter.types'

export interface TextFilterProps {
  /** Current filter value */
  value: string | undefined
  /** Callback when value changes */
  onChange: (value: string | undefined) => void
  /** Filter definition */
  definition: TextFilterDefinition
  /** Whether data is loading */
  isLoading?: boolean
  /** Whether this is mobile view */
  isMobile?: boolean
}

/**
 * Debounced text input filter with search icon and clear button.
 */
export const TextFilter = forwardRef<HTMLInputElement, TextFilterProps>(
  function TextFilter(
    { value, onChange, definition, isLoading = false, isMobile = false },
    ref
  ) {
    const [inputValue, setInputValue] = useState(value ?? '')
    const [isSearching, setIsSearching] = useState(false)

    const debounceMs = definition.debounceMs ?? 300

    // Sync input value when external value changes
    useEffect(() => {
      setInputValue(value ?? '')
    }, [value])

    // Debounced search callback
    const handleDebouncedChange = useDebouncedCallback((newValue: string) => {
      onChange(newValue || undefined)
      setIsSearching(false)
    }, debounceMs)

    const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
      let newValue = e.target.value
      if (definition.maxLength) {
        newValue = newValue.slice(0, definition.maxLength)
      }
      setInputValue(newValue)
      setIsSearching(true)
      handleDebouncedChange(newValue)
    }

    const handleClear = () => {
      setInputValue('')
      onChange(undefined)
      setIsSearching(false)
    }

    const size = isMobile ? 'md' : 'sm'

    return (
      <TextInput
        ref={ref}
        size={size}
        placeholder={definition.placeholder ?? `Search...`}
        value={inputValue}
        onChange={handleChange}
        leftSection={<IconSearch size={16} style={{ opacity: 0.7 }} />}
        rightSection={
          isSearching || isLoading ? (
            <Loader size={16} />
          ) : inputValue ? (
            <ActionIcon
              onClick={handleClear}
              variant="transparent"
              size={isMobile ? 'md' : 'sm'}
              aria-label="Clear search"
            >
              <IconX size={isMobile ? 20 : 16} />
            </ActionIcon>
          ) : null
        }
        aria-label={definition.label}
        style={{ flex: 1, minWidth: isMobile ? undefined : 200 }}
      />
    )
  }
)
