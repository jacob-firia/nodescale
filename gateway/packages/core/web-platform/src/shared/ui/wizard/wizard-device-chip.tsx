// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * WizardDeviceChip - Desktop header chip identifying the device a wizard
 * is anchored to.
 *
 * Mono name (middle-truncated so the Block-Row suffix that distinguishes
 * adjacent rows survives) plus a liveness dot + text label. The full name
 * and MAC live in the hover tooltip; screen readers get the full name via
 * VisuallyHidden. While isOnline is null the chip shows identity only,
 * claiming nothing about liveness.
 */

import type React from 'react'
import { Box, Group, Stack, Text, Tooltip, VisuallyHidden } from '@mantine/core'
import { truncateMiddle } from '../../lib/truncate-middle'
import type { WizardDeviceIdentity } from './wizard.types'

const MONO_FONT = "'JetBrains Mono', monospace"

const CHIP_STYLE = {
  border: '1px solid var(--mantine-color-default-border)',
  borderRadius: 'var(--mantine-radius-sm)',
  background: 'var(--mantine-color-default)',
} as const

const DOT_STYLE = {
  width: 8,
  height: 8,
  borderRadius: '50%',
  flex: 'none',
} as const

const NOWRAP_STYLE = { whiteSpace: 'nowrap' } as const

interface WizardDeviceChipProps {
  device: WizardDeviceIdentity
  /** Middle-truncation budget for the name (default 24 chars) */
  maxNameChars?: number
}

export function WizardDeviceChip({
  device,
  maxNameChars = 24,
}: WizardDeviceChipProps): React.ReactElement {
  const { name, mac, isOnline } = device
  const statusLabel = isOnline === null ? null : isOnline ? 'Online' : 'Offline'
  const displayName = truncateMiddle(name, maxNameChars)
  const isTruncated = displayName !== name

  const tooltipContent = (
    <Stack gap={2}>
      <Text ff={MONO_FONT} fz="sm">
        {name}
      </Text>
      {mac && (
        <Text ff={MONO_FONT} fz="xs" c="dimmed">
          {mac}
        </Text>
      )}
    </Stack>
  )

  return (
    <Tooltip label={tooltipContent} withArrow multiline>
      <Group gap={8} wrap="nowrap" px="sm" py={4} style={CHIP_STYLE}>
        {statusLabel && (
          <Box
            component="span"
            style={DOT_STYLE}
            bg={isOnline ? 'thermal-normal.6' : 'thermal-offline.6'}
            aria-hidden="true"
          />
        )}
        <Text
          ff={MONO_FONT}
          fz="sm"
          style={NOWRAP_STYLE}
          aria-hidden={isTruncated || undefined}
        >
          {displayName}
        </Text>
        {isTruncated && <VisuallyHidden>{name}</VisuallyHidden>}
        {statusLabel && (
          <Text fz="xs" c="dimmed" style={NOWRAP_STYLE}>
            {statusLabel}
          </Text>
        )}
      </Group>
    </Tooltip>
  )
}
