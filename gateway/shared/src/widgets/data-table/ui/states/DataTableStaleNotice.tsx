// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Non-blocking notice shown above rows the table is still holding after a
 * refetch failed.
 *
 * On a slow or lossy gateway link a background poll can fail while the cache
 * still holds a good fleet. Replacing those rows with an error panel destroys
 * information the operator needs and reads as "the fleet is gone"; keeping the
 * rows and saying the link is unhealthy is both truthful and useful. The
 * blocking `DataTableErrorBody` is reserved for a failure with nothing cached.
 *
 * `role="status"` (polite) rather than `role="alert"`: this is a degraded-link
 * advisory, not something that should interrupt what the operator is reading.
 * That role takes its accessible name from the author, so the `aria-label` is
 * load-bearing, not decoration.
 */

import { Alert, Box, Button, Group, Text } from '@mantine/core'
import { IconCloudOff, IconRefresh } from '@tabler/icons-react'

export interface DataTableStaleNoticeProps {
  /** The failure that left these rows stale. */
  error: Error
  /** Retry handler — the same one the blocking error body uses. */
  onRetry?: (() => void) | undefined
}

export function DataTableStaleNotice({
  error,
  onRetry,
}: DataTableStaleNoticeProps): React.ReactElement {
  return (
    <Box px="md" pt="xs" style={{ flexShrink: 0 }}>
      <Alert
        role="status"
        aria-label="Connection problem"
        color="yellow"
        variant="light"
        radius="sm"
        icon={<IconCloudOff size={18} />}
        p="xs"
      >
        <Group justify="space-between" wrap="nowrap" gap="sm">
          <Box style={{ minWidth: 0 }}>
            <Text size="sm" fw={500}>
              Connection problem — showing the last data received
            </Text>
            <Text size="xs" c="dimmed">
              {error.message}
            </Text>
          </Box>
          {onRetry && (
            <Button
              variant="subtle"
              color="yellow"
              size="compact-sm"
              h={44}
              leftSection={<IconRefresh size={16} />}
              onClick={onRetry}
              style={{ flexShrink: 0 }}
            >
              Retry
            </Button>
          )}
        </Group>
      </Alert>
    </Box>
  )
}
