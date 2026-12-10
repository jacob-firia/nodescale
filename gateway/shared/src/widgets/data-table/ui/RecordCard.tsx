// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * RecordCard — shared layout scaffold for mobile "record / log" cards.
 *
 * For tables whose rows are events or log entries rather than devices
 * (command history, mesh stats, event logs, CoAP traffic).
 * The headline answers *what happened*; the timestamp answers *when*; a small
 * field grid carries the detail; an optional status/severity chip is the only
 * color (reserve-for-abnormal still holds — a routine record is quiet grey).
 *
 *   ┌────────────────────────────────────────────┐
 *   │ TITLE (what happened)            STATUS chip │  header
 *   │ when · mono                                  │
 *   │ ── field grid (label / value) ──             │  fields
 *   │ optional footer                              │  footer
 *   └────────────────────────────────────────────┘
 *
 * Decoupling: lives in @iot/ui; variable content (status chip, field values,
 * formatted timestamp) is passed as slots so the scaffold never imports app
 * atoms or formatters.
 */

import type { ReactNode } from 'react'
import type { MantineColor } from '@mantine/core'
import { Box, Divider, Group, SimpleGrid, Stack, Text } from '@mantine/core'
import { MetricCell } from './MetricCell'
import { EntityCard } from '../../../atoms/entity-card'
import classes from './RecordCard.module.css'

export interface RecordCardField {
  readonly label: string
  readonly value: ReactNode
}

export interface RecordCardProps {
  /** Headline — what happened, or the record identity. */
  readonly title: ReactNode
  /** Render the title in the monospace face (ids/codes). */
  readonly monoTitle?: boolean
  /** The "when" — a formatted/relative timestamp node. Rendered quiet + mono. */
  readonly timestamp?: ReactNode
  /** Status / severity chip, supplied by the consumer. Sits top-right. */
  readonly status?: ReactNode
  /** Compact label/value detail grid (2-up). */
  readonly fields?: ReadonlyArray<RecordCardField>
  /** Optional footer (extra context / actions). */
  readonly footer?: ReactNode
  readonly onClick?: React.MouseEventHandler<HTMLDivElement>
  readonly selected?: boolean
  /** Optional border tint — use sparingly, only for abnormal/severe rows. */
  readonly statusColor?: MantineColor
  readonly className?: string
}

const MIN_W_0 = { minWidth: 0 } as const
const NO_SHRINK = { flexShrink: 0 } as const
const FIELD_COLS = { base: 2 } as const

export function RecordCard({
  title,
  monoTitle = false,
  timestamp,
  status,
  fields,
  footer,
  onClick,
  selected,
  statusColor,
  className,
}: RecordCardProps): React.ReactElement {
  return (
    <EntityCard
      {...(onClick ? { onClick } : {})}
      {...(selected !== undefined ? { selected } : {})}
      {...(statusColor ? { statusColor } : {})}
      {...(className ? { className } : {})}
    >
      <Stack gap="sm">
        <Group
          justify="space-between"
          align="flex-start"
          wrap="nowrap"
          gap="sm"
        >
          <Stack gap={2} style={MIN_W_0}>
            <Text fw={600} className={monoTitle ? (classes['mono'] ?? '') : ''}>
              {title}
            </Text>
            {timestamp != null ? (
              <Text size="xs" c="dimmed" className={classes['time'] ?? ''}>
                {timestamp}
              </Text>
            ) : null}
          </Stack>
          {status != null ? <Box style={NO_SHRINK}>{status}</Box> : null}
        </Group>

        {fields && fields.length > 0 ? (
          <>
            <Divider />
            <SimpleGrid cols={FIELD_COLS} spacing="xs" verticalSpacing="xs">
              {fields.map(f => (
                <MetricCell key={f.label} label={f.label} align="flex-start">
                  {f.value}
                </MetricCell>
              ))}
            </SimpleGrid>
          </>
        ) : null}

        {footer != null ? (
          <>
            <Divider />
            <Group gap="sm" wrap="wrap" align="center">
              {footer}
            </Group>
          </>
        ) : null}
      </Stack>
    </EntityCard>
  )
}
