// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * RepositioningBar Component
 *
 * Bottom bar shown during node repositioning mode.
 * Features:
 * - Responsive button sizing (48px on mobile for touch targets)
 * - Safe area padding for notched devices
 * - Slide-up animation (respects reduced motion preference)
 */

import { Button, Box, Group, Stack, Text } from '@mantine/core'
import { useReducedMotion } from '@mantine/hooks'

import { useSiteMapStore } from '../api/site-map.store'
import {
  useUpdateGatewayPosition,
  useUpdateNodePosition,
} from '../api/site-map.mutations'

interface RepositioningBarProps {
  readonly nodeName: string
}

export function RepositioningBar({
  nodeName,
}: RepositioningBarProps): React.ReactElement | null {
  const reducedMotion = useReducedMotion()

  const repositioning = useSiteMapStore(s => s.repositioning)
  const cancelRepositioning = useSiteMapStore(s => s.cancelRepositioning)

  const nodeWrite = useUpdateNodePosition()
  const gatewayWrite = useUpdateGatewayPosition()
  // The gateway's position is the site's location, a settings write; a
  // device's is its own node properties.
  const { handleConfirm, isPending } =
    repositioning.target === 'gateway' ? gatewayWrite : nodeWrite

  if (!repositioning.isActive) return null

  const position = repositioning.currentDragPosition

  return (
    <Box
      style={{
        position: 'absolute',
        bottom: 0,
        left: 0,
        right: 0,
        backgroundColor: 'var(--mantine-color-body)',
        borderTop: '1px solid var(--mantine-color-default-border)',
        padding: 16,
        paddingBottom: 16,
        zIndex: 1000,
        boxShadow: '0 -4px 6px -1px rgba(0, 0, 0, 0.1)',
        // Slide-up animation (respects reduced motion)
        animation: reducedMotion ? 'none' : 'slideUp 0.2s ease-out',
      }}
    >
      <style>
        {`
          @keyframes slideUp {
            from {
              transform: translateY(100%);
              opacity: 0;
            }
            to {
              transform: translateY(0);
              opacity: 1;
            }
          }
        `}
      </style>
      <Stack gap="sm" maw={512} mx="auto">
        <Group justify="space-between">
          <Stack gap="xs">
            <Text fw={500}>Repositioning {nodeName}</Text>
            {position && (
              <Text size="xs" c="dimmed" ff="'JetBrains Mono', monospace">
                {position.lat.toFixed(6)}, {position.lng.toFixed(6)}
              </Text>
            )}
          </Stack>
          {/* Desktop: compact buttons beside the text (visibleFrom="sm") */}
          <Group gap="xs" visibleFrom="sm">
            <Button
              type="button"
              variant="subtle"
              size="sm"
              onClick={cancelRepositioning}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="filled"
              size="sm"
              loading={isPending}
              onClick={handleConfirm}
            >
              Confirm
            </Button>
          </Group>
        </Group>
        {/* Mobile: a full-width action row under the text — `grow` splits the
            bar between the two buttons, so each is a half-width 48px target
            instead of a small pill beside the coordinates. */}
        <Group grow gap="xs" hiddenFrom="sm">
          <Button
            type="button"
            variant="subtle"
            size="md"
            h={48}
            onClick={cancelRepositioning}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="filled"
            size="md"
            h={48}
            loading={isPending}
            onClick={handleConfirm}
          >
            Confirm
          </Button>
        </Group>
      </Stack>
    </Box>
  )
}
