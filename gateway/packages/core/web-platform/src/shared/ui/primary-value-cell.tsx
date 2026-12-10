// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device-list metric column's presentation primitives.
 *
 * A kind's `primaryValueCell` renders one cell of the assets list's metric
 * column. The VALUE is the kind's business (a sensor's temperature, a pump's
 * flow rate, a meter's latest reading), but the CELL
 * is the column's: one icon chip, one monospace figure, one tooltip naming the
 * metric. Keeping that shell here is what stops a pack from quietly styling its
 * own row differently from its neighbours.
 *
 * Colour in this column is reserved for severity. `tone` is therefore opt-in
 * and tints the icon chip AND the figure together — a kind whose value carries
 * no severity (a position, a count) passes none and gets the neutral gray
 * chip against the ISA-101 baseline.
 */

import type { ComponentType } from 'react'
import { Group, Text, ThemeIcon, Tooltip } from '@mantine/core'

/** Row density: `sm` in the grid, `md` on the mobile card. */
export type PrimaryValueSize = 'sm' | 'md'

const THEME_ICON_SIZE = { sm: 'xs', md: 'sm' } as const
const ICON_SIZE = { sm: 12, md: 14 } as const
const TEXT_SIZE = { sm: 'sm', md: 'md' } as const

/**
 * The column's "no reading" state. `label` turns it into a tooltip explaining
 * WHY there is no value (an offline sensor) rather than leaving the operator to
 * read an em-dash as either "zero" or "broken".
 */
export function DimmedDash({
  size,
  label,
  name,
}: {
  readonly size: PrimaryValueSize
  readonly label?: string
  /**
   * What a screen reader hears for the dash ("No value"), where a dash alone
   * would be read as a punctuation mark or skipped.
   */
  readonly name?: string
}) {
  const dash = (
    <Text
      c="dimmed"
      size={TEXT_SIZE[size]}
      opacity={0.6}
      {...(name ? { role: 'img', 'aria-label': name } : {})}
    >
      —
    </Text>
  )
  if (!label) return dash
  return (
    <Tooltip label={label} withArrow>
      {dash}
    </Tooltip>
  )
}

/**
 * One metric cell: severity-or-neutral icon chip, monospace figure, tooltip
 * naming the metric. `value` arrives already formatted — unit preference is a
 * render-edge concern the contributing kind resolves through the generic
 * formatter hooks, so this primitive stays free of any unit vocabulary.
 */
export function PrimaryValueCell({
  label,
  icon: Icon,
  value,
  size,
  tone,
}: {
  readonly label: string
  readonly icon: ComponentType<{ size?: number }>
  readonly value: string
  readonly size: PrimaryValueSize
  readonly tone?: string
}) {
  return (
    <Tooltip label={label} withArrow>
      <Group gap="xs" align="center">
        <ThemeIcon
          size={THEME_ICON_SIZE[size]}
          color={tone ?? 'gray'}
          radius="sm"
        >
          <Icon size={ICON_SIZE[size]} />
        </ThemeIcon>
        {/*
          `c` is spread conditionally rather than passed as `c={tone}`: under
          `exactOptionalPropertyTypes` an explicit `undefined` is not the same
          as an absent prop, and an absent `c` is what makes the value inherit
          the surrounding text colour when a kind contributes no tone. The demo
          shell compiles core with that flag on, so this is a compile error
          there and nowhere else.
        */}
        <Text
          ff="'JetBrains Mono', monospace"
          fw={500}
          size={TEXT_SIZE[size]}
          {...(tone === undefined ? {} : { c: tone })}
        >
          {value}
        </Text>
      </Group>
    </Tooltip>
  )
}
