// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * A value on the right of a label row. A value the device has not reported
 * arrives as a lone dash, and is drawn as the console's dimmed dash, named
 * "Not reported" for a screen reader, so it never reads as a value in the
 * row's full text colour.
 */
import type { ReactElement } from 'react'
import { Text } from '@mantine/core'
import { DimmedDash } from '../../shared/ui/primary-value-cell'

/** What a view model puts where the device has reported nothing. */
export const NOT_REPORTED = '—'

/** The dimmed dash alone, for a table cell. */
export function NotReported(): ReactElement {
  return <DimmedDash size="sm" name="Not reported" />
}

/** A table cell's content: the value, or the dimmed dash. */
export function cellValue(value: string): ReactElement | string {
  return value === NOT_REPORTED ? <NotReported /> : value
}

export function ValueText({
  value,
  mono = false,
}: {
  readonly value: string
  /** Render in a monospace face (identifiers, addresses). */
  readonly mono?: boolean | undefined
}): ReactElement {
  if (value === NOT_REPORTED) return <NotReported />

  return (
    <Text
      size="sm"
      fw={500}
      // Long identifiers (extended addresses) wrap rather than widen the page.
      style={{ overflowWrap: 'anywhere', textAlign: 'right' }}
      {...(mono ? { ff: 'monospace' } : {})}
    >
      {value}
    </Text>
  )
}
