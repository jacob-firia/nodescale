// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Box, Card, Group, Text, Title, useMantineTheme } from '@mantine/core'
import type { SettingsCardProps } from '../domain/settings-layout.types'
import { SCROLL_OFFSET } from './scroll-offset'

/**
 * A settings card: an accent icon and a title, an optional status or action at
 * the heading's far end, an optional line under it, then the content.
 *
 * `SettingsLayout.Section` draws its content in one. A widget whose heading
 * holds its own control (an edit pencil that only the widget knows when to
 * show) draws this itself, and its section is `bare`.
 */
export function SettingsCard({
  id,
  label,
  icon: Icon,
  description,
  status,
  children,
}: SettingsCardProps) {
  // The heading icon takes the console's accent: the theme's primary colour,
  // which is brand-blue wherever no brand sets another.
  const { primaryColor } = useMantineTheme()

  return (
    <Card
      withBorder
      padding="lg"
      id={id}
      style={{ scrollMarginTop: SCROLL_OFFSET }}
    >
      <Group
        gap="xs"
        mb={description ? 0 : 'md'}
        justify="space-between"
        wrap="nowrap"
      >
        {/* The title gives way, the status never does: a long title wraps
            on a phone so a badge such as "Not provisioned" stays whole. */}
        <Group gap="xs" wrap="nowrap" miw={0}>
          <Box c={primaryColor} style={{ flexShrink: 0 }}>
            <Icon size={22} />
          </Box>
          <Title order={3}>{label}</Title>
        </Group>
        {status && <Box style={{ flexShrink: 0 }}>{status}</Box>}
      </Group>
      {description && (
        <Text size="sm" c="dimmed" mt="xs" mb="md">
          {description}
        </Text>
      )}
      {children}
    </Card>
  )
}
