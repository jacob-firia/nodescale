// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Empty state body without any wrapper.
 * Used inside DataTable to keep the header mounted during empty states.
 */

import { Stack, Text, Button, Group, Title } from '@mantine/core'
import { IconRefresh, IconInbox, IconSearch } from '@tabler/icons-react'
import type { DataTableEmptyBodyProps } from './states.types'

export function DataTableEmptyBody({
  message,
  variant = 'card',
  onRetry,
  actionLabel,
  onAction,
  type = 'no-data',
  title,
}: DataTableEmptyBodyProps): React.ReactElement {
  const Icon = type === 'no-results' ? IconSearch : IconInbox
  const displayTitle =
    title ?? (type === 'no-results' ? 'No results found' : 'No data available')
  const displayMessage =
    message ??
    (type === 'no-results'
      ? 'Try adjusting your search or filter criteria'
      : undefined)

  return (
    <Stack
      align="center"
      justify="center"
      gap="md"
      style={{
        flex: 1,
        minHeight: variant === 'panel' ? 0 : 200,
        padding: variant === 'panel' ? 0 : 'var(--mantine-spacing-xl)',
      }}
    >
      <Icon size={48} style={{ opacity: 0.5 }} />
      <Stack gap="xs" align="center">
        <Title order={4} c="dimmed">
          {displayTitle}
        </Title>
        {displayMessage && (
          <Text
            size="sm"
            c="dimmed"
            ta="center"
            maw={320}
            style={{ textWrap: 'balance' }}
          >
            {displayMessage}
          </Text>
        )}
      </Stack>
      {(onRetry || onAction) && (
        <Group gap="sm" mt="sm">
          {onRetry && (
            <Button
              size="md"
              variant="adaptive"
              leftSection={<IconRefresh size={16} />}
              onClick={onRetry}
            >
              Refresh
            </Button>
          )}
          {onAction && actionLabel && (
            <Button
              size="md"
              variant="filled"
              onClick={onAction}
              data-testid="data-table-empty-action"
            >
              {actionLabel}
            </Button>
          )}
        </Group>
      )}
    </Stack>
  )
}
