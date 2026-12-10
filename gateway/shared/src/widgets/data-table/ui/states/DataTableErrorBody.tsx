// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Error state body without any wrapper.
 * Used inside DataTable to keep the header mounted during error states.
 */

import { Stack, Text, Button, Title } from '@mantine/core'
import { IconRefresh, IconAlertTriangle } from '@tabler/icons-react'
import type { DataTableErrorBodyProps } from './states.types'

export function DataTableErrorBody({
  error,
  variant = 'card',
  title = 'Failed to load data',
  onRetry,
}: DataTableErrorBodyProps): React.ReactElement {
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
      <IconAlertTriangle size={48} color="var(--mantine-color-red-6)" />
      <Stack gap="xs" align="center">
        <Title order={4} c="red.6">
          {title}
        </Title>
        <Text size="sm" c="dimmed" ta="center" maw={320}>
          {error.message}
        </Text>
      </Stack>
      {onRetry && (
        <Button
          variant="adaptive"
          color="red"
          size="md"
          leftSection={<IconRefresh size={16} />}
          onClick={onRetry}
          mt="sm"
        >
          Try Again
        </Button>
      )}
    </Stack>
  )
}
