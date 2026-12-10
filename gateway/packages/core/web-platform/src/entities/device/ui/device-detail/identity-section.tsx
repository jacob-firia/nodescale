// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * DeviceDetailIdentitySection Component
 *
 * Device identification info (MAC, IP) with copy-to-clipboard.
 */

import { Box, CopyButton, Stack, Text, Tooltip } from '@mantine/core'
import type { NodeDetail } from '../../../../shared/api'
import { DeviceDetailMetricRow } from './metric-row'

interface DeviceDetailIdentitySectionProps {
  readonly device: NodeDetail
}

export function DeviceDetailIdentitySection({
  device,
}: DeviceDetailIdentitySectionProps) {
  return (
    <Stack gap="xs">
      <Text size="xs" fw={600} tt="uppercase" c="dimmed">
        Identity
      </Text>
      <DeviceDetailMetricRow label="MAC">
        {device.macAddress ? (
          <CopyButton value={device.macAddress} timeout={2000}>
            {({ copied, copy }) => (
              <Tooltip label={copied ? 'Copied!' : 'Click to copy'} withArrow>
                <Text
                  size="xs"
                  ff="monospace"
                  truncate
                  style={{ maxWidth: 200, cursor: 'pointer' }}
                  onClick={copy}
                  c={copied ? 'teal' : undefined}
                >
                  {device.macAddress}
                </Text>
              </Tooltip>
            )}
          </CopyButton>
        ) : (
          <Text size="xs" c="dimmed">
            —
          </Text>
        )}
      </DeviceDetailMetricRow>
      {device.ipAddress && (
        <DeviceDetailMetricRow label="IP">
          <Box style={{ flex: 1, minWidth: 0 }}>
            <CopyButton value={device.ipAddress} timeout={2000}>
              {({ copied, copy }) => (
                <Tooltip label={copied ? 'Copied!' : 'Click to copy'} withArrow>
                  <Text
                    size="xs"
                    ff="monospace"
                    style={{
                      wordBreak: 'break-all',
                      textAlign: 'right',
                      cursor: 'pointer',
                    }}
                    onClick={copy}
                    c={copied ? 'teal' : undefined}
                  >
                    {device.ipAddress}
                  </Text>
                </Tooltip>
              )}
            </CopyButton>
          </Box>
        </DeviceDetailMetricRow>
      )}
    </Stack>
  )
}
