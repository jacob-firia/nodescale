// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmSummaryCard Component
 *
 * At-a-glance alarm summary for a single device (any kind): active count in the
 * header badge, unacknowledged count, the most recent active alarm message, and
 * a link to the Alarms tab. Used on the System tab for every device type and on
 * every Overview row.
 *
 * Sourced from the **alarm entity** keyed by `nodeId` — the counts query
 * (badge) and the active-alarm list (most-recent message) — NOT
 * `NodeDetail.alarms`, which lagged the live hero next to it (the
 * flicker). Both poll on the alarm lists' 5 s clock, so the badge and the
 * message line beside it never disagree for longer than one poll.
 */

import { useNavigate } from 'react-router-dom'
import { Group, Stack, Text, Badge, Anchor, Skeleton } from '@mantine/core'
import {
  IconBell,
  IconAlertOctagon,
  IconCheck,
  IconOctagonFilled,
} from '@tabler/icons-react'
import { InfoCard } from '@iot/ui/atoms'
import { SKELETON_H } from '@iot/ui/theme'
import { useAlarmCounts, useAlarmList } from '../../alarm'

interface AlarmSummaryCardProps {
  /** Node id whose alarms to summarize. */
  nodeId: string
}

// Covers any device's concurrent active alarms (64 alarm bits max); the
// most-recent line reduces over these client-side.
const ACTIVE_ALARM_PAGE_SIZE = 50

export function AlarmSummaryCard({ nodeId }: AlarmSummaryCardProps) {
  const navigate = useNavigate()

  // Badge counts, from the gateway's per-device count.
  const { data: counts, isLoading: countsLoading } = useAlarmCounts({
    filters: { nodeId },
  })
  // Most-recent active alarm for the message line: the device's active list,
  // as the gateway filters and sorts it.
  const { data: activeList } = useAlarmList({
    page: 1,
    pageSize: ACTIVE_ALARM_PAGE_SIZE,
    filters: { nodeId, status: 'active' },
  })

  // "Active" excludes returned-to-normal. Read from the gateway rather than
  // summed here: this card and the sidebar badge answer the same question, and
  // summing it locally is how they drifted apart before.
  const activeCount = counts?.annunciated ?? 0
  const unacknowledgedCount = counts?.activeUnacknowledged ?? 0
  const hasAlarms = activeCount > 0

  const activeAlarms = activeList?.items ?? []
  const mostRecent =
    activeAlarms.length > 0
      ? activeAlarms.reduce((latest, alarm) =>
          alarm.timestamp.valueOf() > latest.timestamp.valueOf()
            ? alarm
            : latest
        )
      : null

  // First load: show a fixed-size skeleton badge so it doesn't flash
  // "Normal" before the count arrives (the common Normal body is unchanged,
  // so layout is stable for the typical device).
  const statusBadge = countsLoading ? (
    <Skeleton height={SKELETON_H.stat} width={92} />
  ) : hasAlarms ? (
    <Badge
      component="button"
      color="red"
      variant="filled"
      size="lg"
      leftSection={<IconOctagonFilled size={12} aria-hidden="true" />}
      aria-label={`${activeCount} active alarms — click to view`}
      onClick={() => navigate('../alarms', { relative: 'path' })}
      style={{ cursor: 'pointer' }}
    >
      {activeCount} Active
    </Badge>
  ) : (
    <Badge
      color="green"
      size="lg"
      leftSection={<IconCheck size={12} aria-hidden="true" />}
      role="status"
      aria-label="No active alarms"
    >
      Normal
    </Badge>
  )

  return (
    <InfoCard title="Alarm Status" icon={IconBell} actions={statusBadge}>
      <Stack gap="md">
        {/* Alarm details or empty state */}
        {hasAlarms ? (
          <Stack gap="xs">
            {unacknowledgedCount > 0 && (
              <Group gap="xs">
                <IconAlertOctagon
                  size={14}
                  color="var(--mantine-color-red-6)"
                  aria-hidden="true"
                />
                <Text size="sm" c="red">
                  {unacknowledgedCount} unacknowledged
                </Text>
              </Group>
            )}
            {mostRecent && (
              <Stack gap="xs">
                <Text size="xs" c="dimmed" tt="uppercase">
                  Most Recent
                </Text>
                <Text size="sm" lineClamp={1}>
                  {mostRecent.message}
                </Text>
                <Text size="xs" c="dimmed">
                  {mostRecent.timestamp.toString()}
                </Text>
              </Stack>
            )}
          </Stack>
        ) : (
          <Text size="sm" c="dimmed">
            No active alarms
          </Text>
        )}

        <Anchor
          size="sm"
          component="button"
          onClick={() => navigate('../alarms', { relative: 'path' })}
        >
          View Alarm History →
        </Anchor>
      </Stack>
    </InfoCard>
  )
}
