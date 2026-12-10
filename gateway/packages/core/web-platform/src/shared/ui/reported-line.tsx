// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * ReportedLine — the device's own value, under a control that holds the target.
 *
 * On a form the input *is* the target row: it shows what the operator asked
 * for, because a control that stops showing what was asked for has thrown away
 * the only record of it. This is the other half of the pair a setting needs —
 * what the device last reported — rendered as plain data under the input.
 *
 * It is always present, including when the two agree. A line that appears only
 * on divergence makes its own absence ambiguous between "the write landed" and
 * "the device has never said", which is the reading the operator most needs to
 * tell apart. Nothing here narrates the gap: no chip, no age, no undo. Two
 * values an operator can read are the feedback.
 *
 * It also renders the same whether or not the device is answering. A dim for
 * silence would be the same visual change that a diverged pair already means,
 * on the same row — so a late write and a quiet device would look alike. The
 * page-header freshness dot tells the offline story, in words, on every page
 * this line appears on.
 */

import { Text } from '@mantine/core'

export interface ReportedLineProps {
  /** The device's value, already formatted for display. */
  readonly value: React.ReactNode
}

export function ReportedLine({ value }: ReportedLineProps): React.ReactElement {
  return (
    <Text size="sm" mt={4}>
      Reported {value}
    </Text>
  )
}
