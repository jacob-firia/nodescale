// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SwitchFilter Component
 *
 * Boolean toggle filter rendered as a Mantine Switch.
 * Used for on/off filters like "Faulted Only".
 */

import { Group, Switch, Badge, Text } from '@mantine/core'
import type { SwitchFilterDefinition } from '../../../domain/data-table.filter.types'

export interface SwitchFilterProps {
  /** Current filter value */
  value: boolean | undefined
  /** Callback when value changes */
  onChange: (value: boolean | undefined) => void
  /** Filter definition */
  definition: SwitchFilterDefinition
  /** Counts for each option value */
  counts?: Record<string, number> | undefined
  /** Whether data is loading */
  isLoading?: boolean | undefined
}

/**
 * Boolean toggle filter rendered as a Mantine Switch.
 * When toggled on, sets value to `true`. When toggled off, sets value to `undefined` (cleared).
 */
export function SwitchFilter({
  value,
  onChange,
  definition,
  counts,
}: SwitchFilterProps): React.ReactElement {
  const trueCount = counts?.[definition.countField ?? '']

  return (
    <Switch
      label={
        <Group gap="xs">
          <Text size="sm">{definition.label}</Text>
          {definition.showCounts && trueCount !== undefined && (
            <Badge size="sm" color={definition.color ?? 'red'}>
              {trueCount}
            </Badge>
          )}
        </Group>
      }
      checked={value === true}
      onChange={e => onChange(e.currentTarget.checked ? true : undefined)}
      {...(definition.color != null && { color: definition.color })}
    />
  )
}
