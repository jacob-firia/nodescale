// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Dashboard Error State
 *
 * A card-wrapped alert with an optional retry, used by the dashboard tiles.
 * Banner pattern for system-wide issues, sized for industrial field use.
 *
 * Touch targets sized for field use (44px minimum).
 */

import { Alert, Button, Group } from '@mantine/core'
import { IconAlertCircle, IconRefresh } from '@tabler/icons-react'
import { BaseCard } from '@iot/ui/atoms'

interface DashboardErrorStateProps {
  readonly error: Error
  readonly title?: string
  readonly onRetry?: () => void
}

export function DashboardErrorState({
  error,
  title = 'Failed to load',
  onRetry,
}: DashboardErrorStateProps): React.ReactElement {
  return (
    <BaseCard padding="md">
      <Alert
        color="red"
        icon={<IconAlertCircle size={18} aria-hidden="true" />}
        title={title}
        role="alert"
        aria-live="polite"
      >
        {error.message}
        {onRetry && (
          <Group mt="md">
            <Button
              size="md"
              variant="adaptive"
              color="red"
              leftSection={<IconRefresh size={16} aria-hidden="true" />}
              onClick={onRetry}
              style={{ minHeight: '44px' }}
              aria-label="Retry loading"
            >
              Retry
            </Button>
          </Group>
        )}
      </Alert>
    </BaseCard>
  )
}
