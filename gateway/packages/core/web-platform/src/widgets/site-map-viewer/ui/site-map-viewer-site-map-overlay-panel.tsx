// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * OverlayPanelContent Component
 *
 * Content for overlay management panel. Used inside AppDrawer.
 * Handles file upload with Dropzone, opacity control, and delete operations.
 */

import { useCallback, useState } from 'react'
import { Alert, Button, Stack, Group, Text, Box, Slider } from '@mantine/core'
import { Dropzone, IMAGE_MIME_TYPE } from '@mantine/dropzone'
import { useDebouncedCallback } from '@mantine/hooks'
import {
  IconAlertCircle,
  IconArrowsMaximize,
  IconPhoto,
  IconTrash,
  IconUpload,
  IconX,
} from '@tabler/icons-react'

import { useQueryClient } from '@tanstack/react-query'

import { ApiError } from '../../../shared/lib/api-errors'
import { useRoleMayDo } from '../../../shared/lib/roles'
import {
  uploadOverlay,
  deleteOverlay,
  updateOverlay,
  type SavedOverlay,
} from '../api/site-map.overlay.queries'
import type { ArrayBounds } from '../api/overlay.schema'

import { overlayKeys } from '../api/overlay.keys'
import { useSiteMapStore } from '../api/site-map.store'
import { OVERLAY_DEFAULTS } from '../model/site-map.constants'
import { initialOverlayBounds } from '../model/overlay-placement.rules'

interface OverlayPanelContentProps {
  onClose: () => void
}

const MAX_FILE_SIZE = 5 * 1024 * 1024 // 5MB

const DROPZONE_GROUP_STYLE = { pointerEvents: 'none' as const } as const
const TEXT_CENTER_STYLE = { textAlign: 'center' as const } as const
const OVERLAY_PREVIEW_GROUP_STYLE = {
  backgroundColor:
    'color-mix(in srgb, var(--mantine-color-blue-6) 10%, transparent)',
  borderRadius: 8,
} as const
const OVERLAY_THUMBNAIL_STYLE = {
  width: 64,
  height: 64,
  objectFit: 'cover' as const,
  borderRadius: 4,
} as const
const FLEX_1_STYLE = { flex: 1 } as const

export function OverlayPanelContent({
  onClose,
}: OverlayPanelContentProps): React.ReactElement {
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmingDelete, setConfirmingDelete] = useState(false)
  const queryClient = useQueryClient()
  // The map controls offer this panel only to a role that may change the
  // overlay; each control still checks its own operation.
  const mayUpload = useRoleMayDo('POST /api/v1/overlays')
  const mayUpdate = useRoleMayDo('PATCH /api/v1/overlays')
  const mayDelete = useRoleMayDo('DELETE /api/v1/overlays')

  const overlay = useSiteMapStore(s => s.overlay)
  const viewportBounds = useSiteMapStore(s => s.viewportBounds)
  const mapCenter = useSiteMapStore(s => s.mapView.center)
  const setOverlay = useSiteMapStore(s => s.setOverlay)
  const removeOverlay = useSiteMapStore(s => s.removeOverlay)
  const updateOverlayOpacity = useSiteMapStore(s => s.updateOverlayOpacity)
  const startOverlayPositioning = useSiteMapStore(
    s => s.startOverlayPositioning
  )

  const calculateInitialBounds = useCallback(
    () => initialOverlayBounds(viewportBounds, mapCenter),
    [viewportBounds, mapCenter]
  )

  const getErrorMessage = (err: unknown): string => {
    if (err instanceof ApiError) {
      return err.detail
    }
    if (err instanceof Error) {
      return err.message
    }
    return 'An unexpected error occurred'
  }

  const handleFileDrop = useCallback(
    async (files: File[]) => {
      const file = files[0]
      if (!file) return

      setConfirmingDelete(false)
      setError(null)
      setUploading(true)
      try {
        const bounds = calculateInitialBounds()
        const result = await uploadOverlay(
          file,
          bounds,
          OVERLAY_DEFAULTS.INITIAL_OPACITY
        )
        setOverlay(
          result.url,
          bounds,
          OVERLAY_DEFAULTS.INITIAL_OPACITY,
          result.id
        )
        // Keep the saved-overlay query cache in step, so the hydration
        // effect never re-seeds the store from a pre-upload snapshot.
        queryClient.setQueryData<SavedOverlay | null>(overlayKeys.current(), {
          id: result.id ?? '',
          url: result.url,
          bounds,
          opacity: OVERLAY_DEFAULTS.INITIAL_OPACITY,
        })
        setError(null)
      } catch (err) {
        setError(getErrorMessage(err))
      } finally {
        setUploading(false)
      }
    },
    [calculateInitialBounds, setOverlay, queryClient]
  )

  const handleDropReject = useCallback(() => {
    setError('Please select a valid image file (PNG, JPG, or GIF) under 5MB')
  }, [])

  // Debounced API call for opacity changes to prevent rapid requests
  const debouncedUpdateOverlay = useDebouncedCallback(
    async (opacity: number, bounds: ArrayBounds) => {
      try {
        await updateOverlay({ opacity, bounds })
      } catch {
        // Opacity update failed silently - UI still shows correct value
      }
    },
    300
  )

  const handleOpacityChange = useCallback(
    (value: number) => {
      updateOverlayOpacity(value) // Update UI immediately
      if (overlay?.bounds) {
        debouncedUpdateOverlay(value, overlay.bounds) // Debounce API call
      }
    },
    [overlay?.bounds, updateOverlayOpacity, debouncedUpdateOverlay]
  )

  const handlePositionOverlay = useCallback(() => {
    startOverlayPositioning()
    onClose()
  }, [startOverlayPositioning, onClose])

  const handleDeleteClick = useCallback(() => {
    setConfirmingDelete(true)
    setError(null)
  }, [])

  const handleDeleteConfirm = useCallback(async () => {
    setUploading(true)
    try {
      await deleteOverlay()
      removeOverlay()
      queryClient.setQueryData<SavedOverlay | null>(overlayKeys.current(), null)
      setError(null)
      onClose()
    } catch (err) {
      setError(getErrorMessage(err))
      setConfirmingDelete(false)
    } finally {
      setUploading(false)
    }
  }, [removeOverlay, onClose, queryClient])

  const handleDeleteCancel = useCallback(() => {
    setConfirmingDelete(false)
  }, [])

  const hasOverlay = !!overlay?.url

  return (
    <Stack gap="md">
      {error && (
        <Alert
          color="red"
          icon={<IconAlertCircle size={16} aria-hidden="true" />}
        >
          {error}
        </Alert>
      )}

      {!hasOverlay ? (
        <Dropzone
          onDrop={handleFileDrop}
          onReject={handleDropReject}
          accept={IMAGE_MIME_TYPE}
          maxSize={MAX_FILE_SIZE}
          loading={uploading}
          multiple={false}
          disabled={!mayUpload}
        >
          <Group justify="center" gap="xl" py="xl" style={DROPZONE_GROUP_STYLE}>
            <Dropzone.Accept>
              <IconUpload
                size={52}
                stroke={1.5}
                color="var(--mantine-color-blue-6)"
              />
            </Dropzone.Accept>
            <Dropzone.Reject>
              <IconX
                size={52}
                stroke={1.5}
                color="var(--mantine-color-red-6)"
              />
            </Dropzone.Reject>
            <Dropzone.Idle>
              <IconPhoto size={52} stroke={1.5} opacity={0.4} />
            </Dropzone.Idle>

            <Stack gap="xs" style={TEXT_CENTER_STYLE}>
              <Text size="lg" fw={500}>
                Drop image here
              </Text>
              <Text size="sm" c="dimmed">
                or click to select a file
              </Text>
              <Text size="xs" c="dimmed">
                PNG, JPG, GIF up to 5MB
              </Text>
            </Stack>
          </Group>
        </Dropzone>
      ) : (
        <>
          <Group gap="md" p="md" style={OVERLAY_PREVIEW_GROUP_STYLE}>
            <img
              src={overlay.url}
              alt="Overlay"
              style={OVERLAY_THUMBNAIL_STYLE}
            />
            <Box style={FLEX_1_STYLE}>
              <Text size="sm" fw={500}>
                Overlay Image
              </Text>
              <Text size="xs" c="dimmed">
                Opacity: {overlay.opacity}%
              </Text>
            </Box>
          </Group>

          <Stack gap="xs">
            <Text
              size="xs"
              fw={500}
              c="dimmed"
              tt="uppercase"
              component="label"
            >
              Transparency
            </Text>
            <Slider
              disabled={!mayUpdate}
              min={OVERLAY_DEFAULTS.MIN_OPACITY}
              max={OVERLAY_DEFAULTS.MAX_OPACITY}
              value={overlay.opacity}
              onChange={handleOpacityChange}
              aria-label="Overlay transparency"
            />
            <Text size="sm" fw={500} ta="center">
              {overlay.opacity}%
            </Text>
          </Stack>

          <Stack gap="xs" pt="xs">
            <Button
              type="button"
              variant="filled"
              fullWidth
              leftSection={<IconArrowsMaximize size={20} aria-hidden="true" />}
              onClick={handlePositionOverlay}
              disabled={!mayUpdate}
            >
              Position Overlay
            </Button>

            <Dropzone
              onDrop={handleFileDrop}
              onReject={handleDropReject}
              accept={IMAGE_MIME_TYPE}
              maxSize={MAX_FILE_SIZE}
              loading={uploading}
              multiple={false}
              disabled={!mayUpload}
              p="sm"
            >
              <Text size="sm" ta="center" c="dimmed">
                Drop new image or click to replace
              </Text>
            </Dropzone>

            {!confirmingDelete ? (
              <Button
                type="button"
                variant="outline"
                color="red"
                fullWidth
                leftSection={<IconTrash size={20} aria-hidden="true" />}
                onClick={handleDeleteClick}
                disabled={uploading || !mayDelete}
              >
                Delete Overlay
              </Button>
            ) : (
              <Stack gap="xs">
                <Alert
                  color="red"
                  icon={<IconAlertCircle size={16} aria-hidden="true" />}
                >
                  <Text size="sm" fw={500}>
                    Delete this overlay? This cannot be undone.
                  </Text>
                </Alert>
                <Group grow>
                  <Button
                    type="button"
                    variant="default"
                    onClick={handleDeleteCancel}
                    disabled={uploading}
                  >
                    Cancel
                  </Button>
                  <Button
                    type="button"
                    color="red"
                    loading={uploading}
                    onClick={handleDeleteConfirm}
                  >
                    Delete
                  </Button>
                </Group>
              </Stack>
            )}
          </Stack>
        </>
      )}
    </Stack>
  )
}
