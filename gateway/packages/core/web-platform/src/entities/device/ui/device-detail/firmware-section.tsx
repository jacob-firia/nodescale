// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailFirmwareSection Component
 *
 * Shared firmware version display for side sheet panels: a row per image
 * target the gateway serves, its label beside the node's version and its
 * description as the tooltip. Until the list arrives, a row per version the
 * node reports, by its id.
 */

import { Group, Stack, Text, Tooltip } from '@mantine/core'

import { toFirmwareVersionRows } from '../../../firmware'
import { useFirmwareTargets } from '../../../firmware/api'

interface DeviceDetailFirmwareSectionProps {
  /** The node's running version per image-target id (`firmwareVersions`). */
  readonly versions: Readonly<Record<string, number | null>> | null | undefined
}

export function DeviceDetailFirmwareSection({ versions }: DeviceDetailFirmwareSectionProps) {
  const targets = useFirmwareTargets()
  const rows = toFirmwareVersionRows(versions, targets.data ?? [])
  return (
    <Stack gap="xs">
      <Text size="xs" fw={600} tt="uppercase" c="dimmed">
        Firmware
      </Text>
      <Group gap="md">
        {rows.map(row => {
          const text = (
            <Text size="xs">
              {row.label}:{' '}
              <Text span ff="monospace">
                {row.version ?? '—'}
              </Text>
            </Text>
          )
          return row.description ? (
            <Tooltip key={row.id} label={row.description} withArrow>
              {text}
            </Tooltip>
          ) : (
            <span key={row.id}>{text}</span>
          )
        })}
      </Group>
    </Stack>
  )
}
