// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * EmptyState: what a card shows when it has nothing to list. An icon and one
 * sentence on a row, centred, and below them what the person can do about it
 * (a button), or why they can't.
 *
 * When the sentence does not fit beside its icon (a phone), it moves under
 * the icon and both stay centred, rather than squeezing into a narrow column
 * beside it. QueryCard draws its empty branch with this, so every card's
 * empty state reads the same.
 */

import type { ReactNode } from 'react'
import { Box, Stack, Text } from '@mantine/core'
import { IconInbox, type Icon } from '@tabler/icons-react'

export interface EmptyStateProps {
  /** The sentence that says what is empty. */
  readonly message: ReactNode
  /** Icon beside (or above) the sentence. Default: IconInbox. */
  readonly icon?: Icon
  /** Below the sentence: the action that fills the card, or why the role can't take it. */
  readonly children?: ReactNode
}

export function EmptyState({
  message,
  icon: EmptyIcon = IconInbox,
  children,
}: EmptyStateProps): ReactNode {
  return (
    <Stack align="center" gap="md" py="xl" ta="center">
      <Box
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'center',
          alignItems: 'center',
          gap: 'var(--mantine-spacing-sm)',
          maxWidth: '100%',
        }}
      >
        <EmptyIcon
          size={20}
          color="var(--mantine-color-dimmed)"
          aria-hidden="true"
        />
        {/* No shrinking: a sentence that does not fit beside the icon wraps
            to its own row, under it, instead of into a narrow column. */}
        <Text size="sm" c="dimmed" style={{ flexShrink: 0, maxWidth: '100%' }}>
          {message}
        </Text>
      </Box>
      {children}
    </Stack>
  )
}
