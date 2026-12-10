// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmMobileCard Component
 *
 * Custom mobile card layout for alarms in DataTable.
 * - Header: causality icon, node name, state badge (RTN-yellow), chevron
 * - Kind row: alarm type badge + recovery hint (requires-service / self-clearing)
 * - Message row: alarm message (bold) + generated "why" description (muted)
 * - Metrics footer: Started | RTN/Trips/Duration/Ack | Current value
 */

import { IconChevronRight, IconRefresh, IconTool } from '@tabler/icons-react'

const FLEX_1_STYLE = { flex: 1 } as const
const CHEVRON_STYLE = { flexShrink: 0, opacity: 0.4 } as const
const METRICS_COLS = { base: 2, xs: 3 } as const
import { ActionIcon, Badge, Group, Stack, Text } from '@mantine/core'
import { DataCard, MetricCell } from '@iot/ui/widgets/data-table'
import type { KindWordedAlarm } from '../model/alarm.rules'
import type { NavigationContext } from '../../../shared/lib/navigation-context'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import { useFormattedTimestamp } from '../../../shared/hooks'
import { DeviceNameLink } from '../../../shared/ui/device-name-link'
import { AlarmCausalityIcon } from './alarm-causality-icon'
import { AlarmStateBadge } from './alarm-state-badge'
import { AlarmTypeBadge } from './alarm-type-badge'
import { formatDuration } from '../../../shared/lib/duration-utils'
import {
  generateAlarmDescription,
  formatAlarmLiveValue,
  alarmRecovery,
  alarmMiddleMetric,
} from '../model/alarm.rules'

interface AlarmMobileCardProps {
  alarm: KindWordedAlarm
  /**
   * Optional navigation context for the device-name link. Lets the
   * device-detail page render the correct breadcrumb trail back to the
   * alarm list the operator came from.
   */
  navContext?: NavigationContext
  /**
   * Opens the alarm. Given, the chevron is a named button, which is the
   * keyboard's way in: the card itself cannot be a button, since it holds
   * the device link, and a link inside a button is nested interactive
   * content that a screen reader cannot reach.
   */
  onOpen?: () => void
}

const MIDDLE_LABEL: Record<ReturnType<typeof alarmMiddleMetric>, string> = {
  rtn: 'RTN',
  trips: 'Trips',
  duration: 'Duration',
  ack: 'Ack',
}

export function AlarmMobileCard({
  alarm,
  navContext,
  onOpen,
}: AlarmMobileCardProps): React.ReactElement {
  const tempFormatter = useTemperatureFormatter()
  const rtnAtTimeLabel = useFormattedTimestamp(alarm.rtnAt, 'time')
  const acknowledgedAtTimeLabel = useFormattedTimestamp(
    alarm.acknowledgedAt,
    'time'
  )
  const timestampTimeLabel = useFormattedTimestamp(alarm.timestamp, 'time')

  // The "why" line under the message. A kind's own sentence already names
  // the reading and the threshold, so a card worded by its kind shows no
  // second line repeating it; the generated one is for a record with only a
  // label.
  const description = alarm.messageFromKind
    ? alarm.message
    : generateAlarmDescription(alarm, tempFormatter)
  const recovery = alarmRecovery(alarm.type)

  // Middle metric (selection is pure; the value is formatted here)
  const middle = alarmMiddleMetric(alarm)
  const middleValue =
    middle === 'rtn'
      ? (rtnAtTimeLabel ?? '-')
      : middle === 'trips'
        ? String(alarm.occurrenceCount)
        : middle === 'duration'
          ? (formatDuration(alarm.duration) ?? '-')
          : (acknowledgedAtTimeLabel ?? '-')

  return (
    <DataCard>
      {/* Header row: Icon + Node + Badge + Chevron */}
      <DataCard.Header>
        <Group gap="xs" align="center" style={FLEX_1_STYLE}>
          <AlarmCausalityIcon
            causality={alarm.causality}
            color={alarm.typeColor}
            size={20}
          />
          <div style={FLEX_1_STYLE}>
            <DeviceNameLink
              deviceId={alarm.nodeId}
              name={alarm.nodeName}
              truncate
              {...(navContext && { navContext })}
            />
          </div>
        </Group>
        <Group gap="xs" align="center">
          <AlarmStateBadge
            active={alarm.active}
            acknowledged={alarm.acknowledged}
            size="sm"
          />
          {onOpen ? (
            <ActionIcon
              variant="subtle"
              color="gray"
              // The chevron keeps the text colour it had before it became a
              // button, faded as the plain chevron is.
              c="var(--mantine-color-text)"
              size={24}
              // A 24 px target that takes the plain chevron's 16 px in the row.
              m={-4}
              aria-label={`Open the alarm on ${alarm.nodeName}`}
              onClick={e => {
                e.stopPropagation()
                onOpen()
              }}
            >
              <IconChevronRight size={16} style={CHEVRON_STYLE} />
            </ActionIcon>
          ) : (
            <IconChevronRight size={16} style={CHEVRON_STYLE} />
          )}
        </Group>
      </DataCard.Header>

      {/* Kind + recovery hint */}
      <Group gap="xs" align="center" wrap="wrap">
        <AlarmTypeBadge
          type={alarm.type}
          color={alarm.typeColor}
          size="sm"
        />
        {recovery === 'service' ? (
          <Badge
            variant="default"
            size="sm"
            leftSection={<IconTool size={11} aria-hidden="true" />}
          >
            Requires service
          </Badge>
        ) : recovery === 'self-clearing' ? (
          <Badge
            variant="default"
            size="sm"
            leftSection={<IconRefresh size={11} aria-hidden="true" />}
          >
            Self-clearing
          </Badge>
        ) : null}
      </Group>

      {/* Message + why */}
      <Stack gap="xs">
        <Text fw={500} size="sm">
          {alarm.message}
        </Text>
        {description !== alarm.message && (
          <Text size="xs" c="dimmed">
            {description}
          </Text>
        )}
      </Stack>

      {/* Metrics footer: 3 columns */}
      <DataCard.Metrics cols={METRICS_COLS}>
        <MetricCell label="Started">
          <Text size="sm" fw={500} ff="monospace">
            {timestampTimeLabel}
          </Text>
        </MetricCell>
        <MetricCell label={MIDDLE_LABEL[middle]}>
          <Text size="sm" fw={500} ff="monospace">
            {middleValue}
          </Text>
        </MetricCell>
        <MetricCell label="Current">
          <Text size="sm" fw={500} ff="monospace">
            {formatAlarmLiveValue(alarm, tempFormatter)}
          </Text>
        </MetricCell>
      </DataCard.Metrics>
    </DataCard>
  )
}
