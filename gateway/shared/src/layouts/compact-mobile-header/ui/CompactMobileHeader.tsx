// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * CompactMobileHeader Component
 *
 * Consistent mobile page header with icon + title + optional description.
 * Extracts the duplicated pattern from DataTable mobileHeaderPrefix usage
 * across Assets, Alarms, Settings, and other pages.
 *
 * When used inside PageLayout's scroll container, the header scrolls away
 * naturally with the content.
 *
 * @example DataTable mobileHeaderPrefix
 * const mobileHeaderPrefix = useMemo(
 *   () => <CompactMobileHeader icon={IconDevices} title="Assets" description="All devices" />,
 *   [],
 * )
 *
 * @example Standalone in FullWidthLayout
 * <FullWidthLayout>
 *   {isMobile && <CompactMobileHeader icon={IconShield} title="Overview" />}
 *   <SimpleGrid>...</SimpleGrid>
 * </FullWidthLayout>
 */

import { Box, Group, Title, Text, useMantineTheme } from '@mantine/core'

export interface CompactMobileHeaderProps {
  /** Icon component from @tabler/icons-react */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  icon?: React.ComponentType<any>
  /** Page title */
  title: string
  /** Optional description text below the title */
  description?: string
}

export function CompactMobileHeader({
  icon: Icon,
  title,
  description,
}: CompactMobileHeaderProps): React.ReactElement {
  // The icon takes the console's primary colour, as a settings card's heading
  // icon does: a console that names no primary colour keeps the base theme's.
  const { primaryColor } = useMantineTheme()
  return (
    <Box px="md" pt="xs">
      <Group gap="sm" align="center">
        {Icon && (
          <Box c={primaryColor}>
            <Icon size={24} aria-hidden="true" />
          </Box>
        )}
        <Title order={3} size="h4">
          {title}
        </Title>
      </Group>
      {description && (
        <Text size="sm" c="dimmed">
          {description}
        </Text>
      )}
    </Box>
  )
}
