// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardStepHeader - Consistent header for wizard step content
 *
 * Renders a Title (semantic heading) with optional icon and description.
 * Typically wrapped in <Box visibleFrom="md"> by the call site since
 * mobile uses WizardMobileHeader instead.
 */

import type React from 'react'
import { Stack, Group, Box, Title, Text } from '@mantine/core'

interface WizardStepHeaderProps {
  title: string
  description?: string
  icon?: React.ReactNode
}

export function WizardStepHeader({
  title,
  description,
  icon,
}: WizardStepHeaderProps): React.ReactElement {
  return (
    <Stack gap="xs" p="md">
      <Group gap="md" align="center">
        {icon && <Box c="blue.6">{icon}</Box>}
        <Title order={3} size="h4">
          {title}
        </Title>
      </Group>
      {description && (
        <Text size="sm" c="dimmed">
          {description}
        </Text>
      )}
    </Stack>
  )
}
