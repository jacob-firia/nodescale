// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SiteMapStatusLegend
 *
 * The key for marker colour, with a live count beside each status.
 *
 * Always visible, and every status is listed whether or not anything is in it.
 * A legend that hides its empty rows reflows as the field changes state, so the
 * operator has to re-find "Alarm" every time it matters most; a fixed key means
 * "Alarm 0" sits in the same place all day and reads as the reassurance it is.
 *
 * The unplaced-device chip lives here rather than in a toast because it is a
 * standing fact about the map, not an event: a fleet of 105 that draws 96 dots
 * looks complete until something says otherwise.
 */

import { Box, Group, Paper, Stack, Text } from '@mantine/core'

import type { FleetStatusLegendRow } from '../model/site-map.presenters'

interface SiteMapStatusLegendProps {
  readonly rows: ReadonlyArray<FleetStatusLegendRow>
  readonly withoutPositionLabel: string | null
}

export function SiteMapStatusLegend({
  rows,
  withoutPositionLabel,
}: SiteMapStatusLegendProps): React.ReactElement {
  return (
    <Paper
      shadow="sm"
      p="xs"
      radius="md"
      withBorder
      aria-label="Device status legend"
      data-map-control
      style={{
        position: 'absolute',
        left: 'var(--mantine-spacing-md)',
        bottom: 'var(--mantine-spacing-md)',
        zIndex: 500,
        pointerEvents: 'none',
      }}
    >
      <Stack gap={2}>
        {rows.map(row => (
          <Group key={row.status} gap={6} wrap="nowrap">
            <Box
              w={10}
              h={10}
              style={{
                background: row.color,
                borderRadius: 999,
                flexShrink: 0,
              }}
            />
            <Text size="xs" style={{ flex: 1 }}>
              {row.label}
            </Text>
            <Text size="xs" ff="monospace" c="dimmed">
              {row.count}
            </Text>
          </Group>
        ))}

        {withoutPositionLabel !== null && (
          <Text size="xs" c="orange" mt={4}>
            {withoutPositionLabel}
          </Text>
        )}
      </Stack>
    </Paper>
  )
}
