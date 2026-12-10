// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * StatusBanner
 *
 * ISA-101 compliant status banner with left-accent styling and
 * responsive layout. Used by domain-specific banners (a pack's safety
 * or control-authority banners) that share the same visual structure
 * but map different data sources.
 *
 * Desktop: [icon] Title — Message [trailing]
 * Mobile:  [icon] Title [trailing]
 *                 Message
 *          Footer (full-width, both viewports)
 */

import { useMemo, type ReactNode } from 'react'
import { Alert, Box, Group, Stack, Text } from '@mantine/core'

import { leftAccentAlertStyles } from './left-accent-alert-styles'

const TITLE_STYLE = { color: 'var(--_title-color)' } as const
const BOX_PX = { base: 'sm', sm: 'md' } as const
const BOX_PT = { base: 'sm', sm: 'md' } as const

export interface StatusBannerProps {
  /** Mantine color key driving left-accent, title tint, and icon color. */
  readonly color: string
  /** Pre-rendered icon element (e.g., <IconAlertTriangle size={20} />). */
  readonly icon: ReactNode
  /** Bold colored title text. */
  readonly title: string
  /** Accessible label for the Alert root. */
  readonly ariaLabel: string
  /**
   * Primary message after the title.
   * Desktop: inline after em-dash separator.
   * Mobile: below title in smaller dimmed text.
   */
  readonly message?: string | null
  /** Inline content after the message (desktop) / after the title (mobile). */
  readonly trailing?: ReactNode
  /** Full-width content below the title/message row. */
  readonly footer?: ReactNode
}

export function StatusBanner({
  color,
  icon,
  title,
  ariaLabel,
  message,
  trailing,
  footer,
}: StatusBannerProps): React.ReactElement {
  const styles = useMemo(() => leftAccentAlertStyles(color), [color])

  return (
    <Box px={BOX_PX} pt={BOX_PT}>
      <Alert
        color={color}
        icon={icon}
        role="status"
        aria-label={ariaLabel}
        styles={styles}
      >
        {/* Desktop: single row */}
        <Group gap="xs" wrap="wrap" visibleFrom="sm">
          <Text size="sm" fw={700} style={TITLE_STYLE}>
            {title}
          </Text>
          {message && (
            <>
              <Text size="sm" c="dimmed">
                —
              </Text>
              <Text size="sm">{message}</Text>
            </>
          )}
          {trailing}
        </Group>

        {/* Mobile: stacked */}
        <Stack gap="xs" hiddenFrom="sm">
          <Group gap="xs">
            <Text size="sm" fw={700} style={TITLE_STYLE}>
              {title}
            </Text>
            {trailing}
          </Group>
          {message && (
            <Text size="xs" c="dimmed">
              {message}
            </Text>
          )}
        </Stack>

        {footer}
      </Alert>
    </Box>
  )
}
