// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Stack } from '@mantine/core'
import { InfoCard, MetricRow, type InfoCardProps } from '@iot/ui/atoms'

import { ValueText } from './value-text'

import type { LabeledValue } from './device-detail.vm'

/**
 * A card that is also a named landmark, so each part of the device page can be
 * reached (and asserted on) by its title.
 */
export function DetailSection({
  title,
  ...card
}: InfoCardProps & { readonly title: string }): ReactElement {
  return (
    <section aria-label={title} style={{ minWidth: 0 }}>
      <InfoCard title={title} {...card} />
    </section>
  )
}

/** Label/value rows; identifiers render monospace and wrap instead of overflowing. */
export function LabeledRows({
  rows,
}: {
  readonly rows: readonly LabeledValue[]
}): ReactElement {
  return (
    <Stack gap="xs">
      {rows.map(row => (
        <MetricRow key={row.label} label={row.label}>
          <ValueText value={row.value} mono={row.mono} />
        </MetricRow>
      ))}
    </Stack>
  )
}
