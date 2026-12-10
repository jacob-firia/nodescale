// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * OverlayPositioningBar Component
 *
 * Bottom bar shown during overlay positioning mode.
 * Features:
 * - Responsive button sizing (56px on mobile for touch targets)
 * - Safe area padding for notched devices
 * - Slide-up animation (respects reduced motion preference)
 */

import { useCallback, useState } from 'react'

import { Alert, Button, Box, Stack, Group, Text } from '@mantine/core'
// A media query, not responsive props: switches between Stack and Group layout trees; button height uses numeric px values not supported by CSS responsive props
import { useMediaQuery, useReducedMotion } from '@mantine/hooks'
import { IconArrowsMaximize } from '@tabler/icons-react'

import { ApiError } from '../../../shared/lib/api-errors'
import { updateOverlay } from '../api/site-map.overlay.queries'
import { useSiteMapStore } from '../api/site-map.store'

export function OverlayPositioningBar(): React.ReactElement | null {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const isMobile = useMediaQuery('(max-width: 48em)')
  const reducedMotion = useReducedMotion()

  const originalOverlayBounds = useSiteMapStore(s => s.originalOverlayBounds)
  const overlay = useSiteMapStore(s => s.overlay)
  const cancelOverlayPositioning = useSiteMapStore(
    s => s.cancelOverlayPositioning
  )
  const saveOverlayPositioning = useSiteMapStore(s => s.saveOverlayPositioning)

  const isPositioning = originalOverlayBounds !== null

  const handleSave = useCallback(async () => {
    if (!overlay) return

    setSaving(true)
    setError(null)
    try {
      await updateOverlay({ opacity: overlay.opacity, bounds: overlay.bounds })
      saveOverlayPositioning()
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.detail
          : err instanceof Error
            ? err.message
            : 'Failed to save overlay position'
      setError(message)
    } finally {
      setSaving(false)
    }
  }, [overlay, saveOverlayPositioning])

  if (!isPositioning) return null

  // Button sizing for touch targets
  const buttonSize = isMobile ? 'md' : 'sm'
  const buttonHeight = isMobile ? 56 : undefined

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
      <Stack gap="xs" maw={512} mx="auto">
        {error && <Alert color="red">{error}</Alert>}
        {isMobile ? (
          <Stack gap="md">
            <Stack gap="xs">
              <Group gap="xs" align="center">
                <IconArrowsMaximize
                  size={16}
                  color="var(--mantine-color-blue-6)"
                  aria-hidden="true"
                />
                <Text fw={500}>Position Overlay</Text>
              </Group>
              <Text size="xs" c="dimmed">
                Drag corners to resize, center to move
              </Text>
            </Stack>
            <Group gap="sm">
              <Button
                type="button"
                variant="subtle"
                size={buttonSize}
                h={buttonHeight}
                onClick={cancelOverlayPositioning}
                disabled={saving}
                style={{ flex: 2 }}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="filled"
                size={buttonSize}
                h={buttonHeight}
                loading={saving}
                onClick={handleSave}
                style={{ flex: 3 }}
              >
                Save
              </Button>
            </Group>
          </Stack>
        ) : (
          <Group justify="space-between">
            <Stack gap="xs">
              <Group gap="xs" align="center">
                <IconArrowsMaximize
                  size={14}
                  color="var(--mantine-color-blue-6)"
                  aria-hidden="true"
                />
                <Text fw={500}>Position Overlay</Text>
              </Group>
              <Text size="xs" c="dimmed">
                Drag corners to resize, center to move
              </Text>
            </Stack>
            <Group gap="xs">
              <Button
                type="button"
                variant="subtle"
                size={buttonSize}
                h={buttonHeight}
                onClick={cancelOverlayPositioning}
                disabled={saving}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant="filled"
                size={buttonSize}
                h={buttonHeight}
                loading={saving}
                onClick={handleSave}
              >
                Save
              </Button>
            </Group>
          </Group>
        )}
      </Stack>
    </Box>
  )
}
