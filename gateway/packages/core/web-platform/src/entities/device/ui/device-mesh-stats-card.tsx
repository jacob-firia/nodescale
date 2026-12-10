// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Divider, Group, SimpleGrid, Stack, Text } from '@mantine/core'
import { IconNetwork } from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import type { NodeDetail } from '../../../shared/api'
import { IdentifyToggleButton } from '../../../features/identify-node'

export function MeshStatsCard({ device }: { readonly device: NodeDetail }) {
  const meshSuccessRate =
    device.responseCount && device.pollCount
      ? ((device.responseCount / device.pollCount) * 100).toFixed(1)
      : 'N/A'

  return (
    <InfoCard title="Mesh Statistics" icon={IconNetwork}>
      <Stack gap="md">
        <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md">
          <Stack gap="xs">
            <Text size="sm" c="dimmed">
              Poll Count
            </Text>
            <Text size="xl" ff="'JetBrains Mono', monospace">
              {device.pollCount || 0}
            </Text>
          </Stack>
          <Stack gap="xs">
            <Text size="sm" c="dimmed">
              Response Count
            </Text>
            <Text size="xl" ff="'JetBrains Mono', monospace">
              {device.responseCount || 0}
            </Text>
          </Stack>
          <Stack gap="xs">
            <Text size="sm" c="dimmed">
              Success Rate
            </Text>
            <Text size="xl" ff="'JetBrains Mono', monospace">
              {meshSuccessRate}%
            </Text>
          </Stack>
        </SimpleGrid>

        <Divider />

        <Group justify="space-between" align="center">
          <Stack gap="xs">
            <Text size="sm" fw={500}>
              Identify Device
            </Text>
            <Text size="xs" c="dimmed">
              Toggle ID mode to flash device LEDs
            </Text>
          </Stack>
          <IdentifyToggleButton
            nodeId={device.id}
            doId={device.doId}
            isOnline={device.status.online}
          />
        </Group>
      </Stack>
    </InfoCard>
  )
}
