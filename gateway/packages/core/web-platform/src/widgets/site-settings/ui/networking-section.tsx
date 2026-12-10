// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * NetworkingSection — read-only view of the Linux host's network and clock state.
 *
 * Interfaces, addresses, DNS, and NTP/RTC status. Read-only by design: changing
 * any of it means writing host config or restarting host units, which a
 * container should not be able to do.
 */
import { Fragment, useMemo, useCallback } from 'react'
import type { ReactNode } from 'react'
import {
  Alert,
  Badge,
  Button,
  Divider,
  Group,
  Skeleton,
  Stack,
  Text,
} from '@mantine/core'
import {
  IconAlertCircle,
  IconClock,
  IconNetwork,
  IconRouter,
} from '@tabler/icons-react'

import { DataField, InfoCard } from '@iot/ui/atoms'
import { useAccentColor } from '@iot/ui/theme'
import { isRedacted } from '../../../shared/lib/redacted'
import { useHostNetwork } from '../api/network.queries'
import { toNetworkingSectionViewModel } from '../model/network.presenters'
import styles from './networking-section.module.css'

/** An address with a break allowed after each colon. */
function breakableAddress(address: string): ReactNode {
  const parts = address.split(':')
  return parts.map((part, i) =>
    i < parts.length - 1 ? (
      <Fragment key={i}>
        {part}:<wbr />
      </Fragment>
    ) : (
      part
    )
  )
}

const HIDDEN_TITLE = 'Hidden for your role'

/**
 * A value the gateway hid from this role: the bullets as plain dimmed text,
 * never copied, linked, or read as an address.
 */
function HiddenValue(): React.ReactElement {
  return (
    <Text size="sm" c="dimmed" title={HIDDEN_TITLE} data-redacted="">
      ••••••
    </Text>
  )
}

/** A DataField value: the hidden marker shows as such, anything else as text. */
function shown(label: string): React.ReactNode {
  return isRedacted(label) ? <HiddenValue /> : label
}

export function NetworkingSection(): React.ReactElement {
  const accent = useAccentColor()
  const { data, isLoading, error, refetch } = useHostNetwork()

  const viewModel = useMemo(
    () => (data ? toNetworkingSectionViewModel(data) : null),
    [data]
  )

  const handleTryAgain = useCallback(() => {
    refetch()
  }, [refetch])

  if (error && !isLoading) {
    return (
      <Alert
        color="red"
        title="Unable to load network information"
        icon={<IconAlertCircle size={16} aria-hidden="true" />}
      >
        <Stack gap="sm">
          <Text size="sm">{error.message || 'Something went wrong.'}</Text>
          <Button size="sm" color="red" onClick={handleTryAgain}>
            Try again
          </Button>
        </Stack>
      </Alert>
    )
  }

  if (isLoading || !viewModel) {
    return (
      <InfoCard
        title="Networking"
        icon={IconRouter}
        component="section"
        iconAccent
        titleOrder={3}
      >
        <Stack gap="md">
          <Skeleton height={14} width={160} />
          <Skeleton height={20} width={220} />
          <Skeleton height={14} width={140} />
          <Skeleton height={20} width={200} />
        </Stack>
      </InfoCard>
    )
  }

  const { timeSync } = viewModel

  return (
    <Stack gap="md">
      <InfoCard
        title="Host"
        icon={IconRouter}
        component="section"
        iconAccent
        titleOrder={3}
      >
        <Stack gap="sm">
          <DataField label="Hostname" value={shown(viewModel.hostname)} mono />
          <DataField
            label="Default gateway"
            value={shown(viewModel.defaultGatewayLabel)}
            mono
          />
          <DataField
            label="DNS servers"
            value={shown(viewModel.nameserversLabel)}
            mono
          />
          <DataField
            label="Search domains"
            value={shown(viewModel.searchDomainsLabel)}
            mono
          />
        </Stack>
      </InfoCard>

      <InfoCard
        title="Interfaces"
        icon={IconNetwork}
        component="section"
        iconAccent
        titleOrder={3}
      >
        <Stack gap="sm">
          {viewModel.interfaces.length === 0 && (
            <Text size="sm" c="dimmed">
              Interface list unavailable
            </Text>
          )}
          {viewModel.interfaces.map((iface, index) => (
            <Stack key={`${index}-${iface.name}`} gap={4}>
              {index > 0 && <Divider />}
              <Group gap="xs" align="center">
                {isRedacted(iface.name) ? (
                  <HiddenValue />
                ) : (
                  <Text fw={500} ff="monospace" size="sm">
                    {iface.name}
                  </Text>
                )}
                <Badge color={iface.statusColor} size="sm">
                  {iface.statusLabel}
                </Badge>
                {iface.isDefaultRoute && (
                  // The console's accent, as on the other highlights in
                  // Settings.
                  <Badge color={accent} size="sm" variant="light">
                    default route
                  </Badge>
                )}
              </Group>
              {iface.addresses.length > 0 ? (
                <Stack gap={0}>
                  {iface.addresses.map((address, i) =>
                    isRedacted(address) ? (
                      <HiddenValue key={`${i}-${address}`} />
                    ) : (
                      // An IPv6 address has no space to break at; on a phone it
                      // wraps after one of its colons, the rest indented under
                      // it, instead of running out of the card.
                      <Text
                        key={`${i}-${address}`}
                        size="sm"
                        ff="monospace"
                        style={{
                          overflowWrap: 'anywhere',
                          paddingLeft: '2ch',
                          textIndent: '-2ch',
                        }}
                      >
                        {breakableAddress(address)}
                      </Text>
                    )
                  )}
                </Stack>
              ) : (
                <Text size="sm" c="dimmed">
                  No addresses
                </Text>
              )}
              {iface.detailLabel && (
                <Text size="xs" c="dimmed" ff="monospace">
                  {iface.detailLabel}
                </Text>
              )}
            </Stack>
          ))}
        </Stack>
      </InfoCard>

      <InfoCard
        title="Time Synchronization"
        icon={IconClock}
        component="section"
        iconAccent
        titleOrder={3}
      >
        <Stack gap="sm">
          <Group
            justify="space-between"
            align="center"
            className={styles['badgeRow']}
          >
            <Text size="sm" c="dimmed">
              Status
            </Text>
            <Badge color={timeSync.statusColor} size="lg">
              {timeSync.statusLabel}
            </Badge>
          </Group>
          <DataField label="Server" value={shown(timeSync.serverLabel)} mono />
          <DataField label="Clock offset" value={timeSync.offsetLabel} mono />
          <DataField
            label="Root distance"
            value={timeSync.rootDistanceLabel}
            mono
          />
          <DataField label="Stratum" value={timeSync.stratumLabel} />
          <DataField label="Poll interval" value={timeSync.pollIntervalLabel} />
          <DataField
            label="Packets exchanged"
            value={timeSync.packetCountLabel}
          />
          <DataField
            label="Configured servers"
            value={shown(timeSync.configuredServersLabel)}
            mono
          />
          <DataField
            label="Fallback servers"
            value={shown(timeSync.fallbackServersLabel)}
            mono
          />
          {/* "Host timezone", not "Timezone": this is the OS setting from
              timedate1, distinct from the site timezone the rest of the UI
              renders timestamps in (including the RTC reading below). */}
          <DataField
            label="Host timezone"
            value={shown(timeSync.timezoneLabel)}
          />

          <Divider />

          <Group
            justify="space-between"
            align="center"
            className={styles['badgeRow']}
          >
            <Text size="sm" c="dimmed">
              Hardware clock
            </Text>
            <Badge color={timeSync.rtcStatusColor} size="lg">
              {timeSync.rtcStatusLabel}
            </Badge>
          </Group>
          <DataField
            label="Reads"
            value={
              timeSync.rtcTime === null
                ? 'Unknown'
                : timeSync.rtcTime.toString()
            }
            mono
          />
          {timeSync.rtcDetailLabel && (
            <Text size="xs" c="dimmed" ff="monospace">
              {timeSync.rtcDetailLabel}
            </Text>
          )}
        </Stack>
      </InfoCard>
    </Stack>
  )
}
