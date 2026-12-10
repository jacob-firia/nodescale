// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * GatewayPanelContent Component
 *
 * The gateway's panel, opened by clicking its marker: what the app has to say
 * about the gateway (its `summary`, when it gives one), the site's position,
 * and Edit Position, which drags the marker to a new site location.
 */

import { Button, Divider, Group, Stack, Text } from '@mantine/core'
import { IconMapPin } from '@tabler/icons-react'

import { useGatewaySettings } from '../../../entities/settings/api/settings.queries'
import { DisabledReason } from '../../../shared/ui/disabled-reason'
import { useSiteMapStore } from '../api/site-map.store'

interface GatewayPanelContentProps {
  /**
   * The app's own view of the gateway (status, meshes), drawn above the
   * position. Pass a stable (module-level) component.
   */
  readonly summary?: React.ComponentType | undefined
}

export function GatewayPanelContent({
  summary: Summary,
}: GatewayPanelContentProps): React.ReactElement {
  const gateway = useSiteMapStore(s => s.gateway)
  const startGatewayRepositioning = useSiteMapStore(
    s => s.startGatewayRepositioning
  )
  const siteName = useGatewaySettings().data?.siteName?.trim()

  return (
    <Stack gap="md">
      {Summary ? (
        <Summary />
      ) : (
        siteName && (
          <Stack gap="xs">
            <Text size="xs" c="dimmed" tt="uppercase">
              Site
            </Text>
            <Text size="sm">{siteName}</Text>
          </Stack>
        )
      )}

      <Stack gap="xs">
        <Text size="xs" c="dimmed" tt="uppercase">
          Position
        </Text>
        {gateway ? (
          <>
            <Group justify="space-between" gap="xs">
              <Text size="xs" c="dimmed">
                Latitude
              </Text>
              <Text size="xs" ff="'JetBrains Mono', monospace">
                {gateway.lat.toFixed(6)}
              </Text>
            </Group>
            <Group justify="space-between" gap="xs">
              <Text size="xs" c="dimmed">
                Longitude
              </Text>
              <Text size="xs" ff="'JetBrains Mono', monospace">
                {gateway.lng.toFixed(6)}
              </Text>
            </Group>
          </>
        ) : (
          <Text size="sm" c="dimmed">
            The site location is not set
          </Text>
        )}
      </Stack>

      <Divider />
      {/* Moves the site's location in its settings: the gateway is drawn
          where the site is. */}
      <DisabledReason operation="PUT /api/v1/gateway/location">
        {restricted => (
          <Button
            type="button"
            variant="outline"
            size="sm"
            fullWidth
            onClick={() => gateway && startGatewayRepositioning(gateway)}
            disabled={restricted || gateway === null}
            leftSection={<IconMapPin size={16} aria-hidden="true" />}
          >
            Edit Position
          </Button>
        )}
      </DisabledReason>
    </Stack>
  )
}
