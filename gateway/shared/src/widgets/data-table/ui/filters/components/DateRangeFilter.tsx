// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DateRangeFilter Component
 *
 * Date range picker filter for filtering by date ranges.
 */

import { useMemo } from 'react'
import { DatePickerInput, type DatesRangeValue } from '@mantine/dates'
import type {
  DateRangeFilterDefinition,
  DateRangeValue,
} from '../../../domain/data-table.filter.types'
import {
  calendarDayToInputDate,
  inputDateToCalendarDay,
} from '../../../../../shared/lib/timestamp'

export interface DateRangeFilterProps {
  /** Current filter value */
  value: DateRangeValue | undefined
  /** Callback when value changes */
  onChange: (value: DateRangeValue | undefined) => void
  /** Filter definition */
  definition: DateRangeFilterDefinition
  /** Whether this is mobile view */
  isMobile?: boolean
}

/**
 * Date range picker filter using Mantine DatePickerInput.
 *
 * `DateRangeValue` stores `YYYY-MM-DD` strings that denote **site-timezone
 * calendar days**. Mantine's `DatePickerInput` works in **browser-local**
 * time, so a carrier conversion is applied at the Mantine boundary:
 *
 * - Inbound (stored value → picker): `calendarDayToInputDate` parses each
 *   YYYY-MM-DD string into a `Date` at browser-local midnight, making Mantine
 *   highlight the correct cell.
 * - Outbound (picker → stored value): `inputDateToCalendarDay` reads the
 *   browser-local calendar components back from the `Date` Mantine returns
 *   and formats them as `YYYY-MM-DD`.
 *
 * Because both directions use the browser-local convention consistently, the
 * picker round-trips any calendar day losslessly regardless of the operator's
 * timezone.
 */
export function DateRangeFilter({
  value,
  onChange,
  definition,
  isMobile = false,
}: DateRangeFilterProps) {
  const size = isMobile ? 'md' : 'sm'

  // Convert DateRangeValue (site-calendar-day strings) to Mantine tuple format
  // (browser-local-midnight Dates).
  const dateValue = useMemo((): DatesRangeValue => {
    if (!value) {
      return [null, null]
    }

    const start = value.start ? calendarDayToInputDate(value.start) : null
    const end = value.end ? calendarDayToInputDate(value.end) : null

    return [start, end]
  }, [value])

  // Parse min/max boundary dates from the definition using the same carrier
  // convention so Mantine constrains the calendar correctly.
  const minDate = useMemo(() => {
    return definition.minDate
      ? (calendarDayToInputDate(definition.minDate) ?? undefined)
      : undefined
  }, [definition.minDate])

  const maxDate = useMemo(() => {
    return definition.maxDate
      ? (calendarDayToInputDate(definition.maxDate) ?? undefined)
      : undefined
  }, [definition.maxDate])

  const handleChange = (newValue: DatesRangeValue) => {
    const [start, end] = newValue

    // If both are null the operator cleared the range — propagate undefined.
    if (!start && !end) {
      onChange(undefined)
      return
    }

    // `DatesRangeValue` allows `string | Date | null` per Mantine's type.
    // In practice Mantine emits `Date | null` when we supply `Date | null` as
    // value, but TypeScript cannot narrow this. The helper below coerces both
    // cases: a `Date` is converted via `inputDateToCalendarDay`; a string is
    // already in YYYY-MM-DD form (Mantine's DateStringValue) and passes through.
    const toCalendarDay = (v: Date | string): string =>
      v instanceof Date ? inputDateToCalendarDay(v) : v

    onChange({
      start: start ? toCalendarDay(start) : null,
      end: end ? toCalendarDay(end) : null,
    })
  }

  const clearable = definition.clearable !== false // Default to true

  return (
    <DatePickerInput
      type="range"
      size={size}
      value={dateValue}
      onChange={handleChange}
      placeholder={definition.placeholder ?? 'Select date range'}
      style={{ width: definition.width ?? (isMobile ? '100%' : 280) }}
      aria-label={definition.label}
      clearable={clearable}
      {...(minDate && { minDate })}
      {...(maxDate && { maxDate })}
      valueFormat="MMM D, YYYY"
      popoverProps={{
        withinPortal: true,
      }}
    />
  )
}
