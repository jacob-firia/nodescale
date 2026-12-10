// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DataCard Component
 *
 * Slot-based card layout for DataTable mobile cards.
 * Provides three zones: Header, Metrics, Footer.
 */

import { Stack, Group, SimpleGrid, Divider, type SimpleGridProps } from '@mantine/core'
import classes from './DataCard.module.css'

interface DataCardProps {
  children: React.ReactNode
  /** Padding inside the card */
  p?: string
}

function DataCardRoot({ children, p = 'md' }: DataCardProps) {
  return (
    <Stack gap="sm" p={p} className={classes['root'] ?? ''}>
      {children}
    </Stack>
  )
}

/** Header zone: identifier on left, status/badges on right */
interface DataCardHeaderProps {
  children: React.ReactNode
}

function DataCardHeader({ children }: DataCardHeaderProps) {
  return (
    <Group justify="space-between" align="flex-start">
      {children}
    </Group>
  )
}

/** Metrics zone: responsive grid of label-value stat items */
interface DataCardMetricsProps extends Pick<SimpleGridProps, 'cols' | 'spacing'> {
  children: React.ReactNode
}

function DataCardMetrics({ children, cols, spacing = 'xs' }: DataCardMetricsProps) {
  return (
    <>
      <Divider />
      <SimpleGrid
        cols={cols ?? { base: 2, xs: 3 }}
        spacing={spacing}
        className={classes['metrics'] ?? ''}
      >
        {children}
      </SimpleGrid>
    </>
  )
}

/** Footer zone: optional bottom section (alarm badges, actions, timestamps) */
interface DataCardFooterProps {
  children: React.ReactNode
}

function DataCardFooter({ children }: DataCardFooterProps) {
  return (
    <>
      <Divider />
      {children}
    </>
  )
}

export const DataCard = Object.assign(DataCardRoot, {
  Header: DataCardHeader,
  Metrics: DataCardMetrics,
  Footer: DataCardFooter,
})
