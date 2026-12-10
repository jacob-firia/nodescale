// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmDetailContent Component
 *
 * Displays rich alarm details content. Used inside ResponsivePanel.
 * Features: causality icons, generated descriptions, sensor error cards,
 * timeline for re-triggered alarms, inline key-value metrics, and smart acknowledge button.
 * A pack whose alarms carry more than one reading against a trip and a return
 * level adds its cards and rows (`WebPack.alarmDetail`).
 */

import { Suspense } from 'react'
import { Button, Center, Text, Stack, Group, Divider } from '@mantine/core'
// A media query, not responsive props: Button size prop does not accept responsive objects; touch targets require JS-driven sizing
import { useMediaQuery } from '@mantine/hooks'
import { useNavigate } from 'react-router-dom'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import type { KindWordedAlarm } from '../model/alarm.rules'
import { useTemperatureFormatter } from '../../../shared/hooks/use-temperature-formatter'
import { useFormattedTimestamp } from '../../../shared/hooks'
import { MetricRow } from '@iot/ui/atoms'
import { AlarmTypeBadge } from './alarm-type-badge'
import { AlarmStateBadge } from './alarm-state-badge'
import { AlarmCausalityIcon } from './alarm-causality-icon'
import { AlarmConditionBox } from './alarm-condition-box'
import { AlarmSensorErrorCard } from './alarm-sensor-error-card'
import { AlarmTimelineSection } from './alarm-timeline-section'
import {
  alarmDurationSeconds,
  alarmLiveValueLabel,
  alarmValueFormat,
  formatAlarmLiveValue,
  formatSensorDisplay,
  formatAlarmValue,
} from '../model/alarm.rules'
import {
  alarmDetailCards,
  packAlarmIdentityRows,
  packAlarmThresholdRows,
} from '../../../shared/ui/alarm-detail-slots'
import { formatDuration } from '../../../shared/lib/duration-utils'
import { devicePath } from '../../../shared/lib/device-path'

interface AlarmDetailContentProps {
  alarm: KindWordedAlarm | null
  /** Slot for the acknowledge button — composed at the widget layer (FSD: entities don't own features) */
  acknowledgeSlot?: React.ReactNode
}

/** The gateway's tier for the alarm, as the panel names it. */
const SEVERITY_LABELS: Record<Alarm['severity'], string> = {
  critical: 'Critical',
  warning: 'Warning',
  info: 'Info',
}

/**
 * The size of the alarm detail's action buttons: `md` on a phone, where they are touch targets,
 * `sm` beside a desktop table. View Device and the acknowledge slot both take it, so the two
 * buttons stacked at the foot of the detail are one height.
 */
export function useAlarmActionSize(): 'md' | 'sm' {
  return useMediaQuery('(max-width: 48em)') ? 'md' : 'sm'
}

export function AlarmDetailContent({
  alarm,
  acknowledgeSlot,
}: AlarmDetailContentProps): React.ReactElement {
  const navigate = useNavigate()

  const buttonSize = useAlarmActionSize()

  const tempFormatter = useTemperatureFormatter()
  const timestampLabel = useFormattedTimestamp(alarm?.timestamp, 'datetime')
  const rtnAtLabel = useFormattedTimestamp(alarm?.rtnAt, 'datetime')
  const acknowledgedAtLabel = useFormattedTimestamp(
    alarm?.acknowledgedAt,
    'datetime'
  )

  const handleViewDevice = () => {
    if (!alarm?.nodeId) return
    navigate(devicePath(alarm.nodeId, 'overview'))
  }

  if (!alarm) {
    return (
      <Center py="xl">
        <Text c="dimmed">Select an alarm to view details</Text>
      </Center>
    )
  }

  const packCards = alarmDetailCards()
  const identityRows = packAlarmIdentityRows(alarm)
  const thresholdRows = packAlarmThresholdRows(
    alarm,
    alarmValueFormat(tempFormatter)
  )

  const locationParts = alarm.location
    ? [
        alarm.location.building,
        alarm.location.floor,
        alarm.location.zone,
      ].filter(Boolean)
    : []

  return (
    <Stack gap="md">
      {/* Header: CausalityIcon + TypeBadge + StateBadge */}
      <Group gap="xs">
        <AlarmCausalityIcon
          causality={alarm.causality}
          color={alarm.typeColor}
        />
        <AlarmTypeBadge type={alarm.type} color={alarm.typeColor} />
        <AlarmStateBadge
          active={alarm.active}
          acknowledged={alarm.acknowledged}
        />
      </Group>

      {/* Sensor Error Card (conditional) */}
      <AlarmSensorErrorCard alarm={alarm} />

      {/* Condition Box (generated description) */}
      <AlarmConditionBox alarm={alarm} />

      {/* A pack's cards, each for the alarms it explains */}
      {packCards.length > 0 && (
        <Suspense fallback={null}>
          {packCards.map((Card, index) => (
            <Card key={index} alarm={alarm} />
          ))}
        </Suspense>
      )}

      {/* Identity */}
      <Divider />
      <Stack gap="xs">
        <MetricRow label="Device">
          <Text size="sm">{alarm.nodeName}</Text>
        </MetricRow>
        <MetricRow label="Alarm #">
          <Text size="sm">{alarm.alarmId}</Text>
        </MetricRow>
        <MetricRow label="Sensor">
          <Text size="sm">{formatSensorDisplay(alarm)}</Text>
        </MetricRow>
        {identityRows.map(row => (
          <MetricRow key={row.label} label={row.label}>
            <Text size="sm">{row.value}</Text>
          </MetricRow>
        ))}
        <MetricRow label="Severity">
          <Text size="sm">{SEVERITY_LABELS[alarm.severity]}</Text>
        </MetricRow>
      </Stack>

      {/* Threshold Info (conditional) */}
      {(alarm.threshold !== null || thresholdRows.length > 0) && (
        <>
          <Divider />
          <Stack gap="xs">
            {alarm.threshold !== null && (
              <MetricRow label="Threshold">
                <Text size="sm">
                  {formatAlarmValue(
                    alarm,
                    alarm.threshold,
                    alarm.thresholdUnit,
                    tempFormatter
                  )}
                </Text>
              </MetricRow>
            )}
            {alarm.thresholdRtn !== null && (
              <MetricRow label="RTN Threshold">
                <Text size="sm">
                  {formatAlarmValue(
                    alarm,
                    alarm.thresholdRtn,
                    alarm.thresholdUnit,
                    tempFormatter
                  )}
                </Text>
              </MetricRow>
            )}
            {thresholdRows.map(row => (
              <MetricRow key={row.label} label={row.label}>
                <Text size="sm">{row.value}</Text>
              </MetricRow>
            ))}
          </Stack>
        </>
      )}

      {/* Timing Metrics */}
      <Divider />
      <Stack gap="xs">
        <MetricRow label="Started">
          <Text size="sm">{timestampLabel}</Text>
        </MetricRow>
        <MetricRow label="Duration">
          <Text size="sm">
            {formatDuration(alarmDurationSeconds(alarm)) ?? '-'}
          </Text>
        </MetricRow>
        <MetricRow label="RTN">
          <Text size="sm">{rtnAtLabel ?? '-'}</Text>
        </MetricRow>
        <MetricRow label={alarmLiveValueLabel(alarm)}>
          <Text size="sm">{formatAlarmLiveValue(alarm, tempFormatter)}</Text>
        </MetricRow>
      </Stack>

      {/* Timeline Section (conditional - re-triggered) */}
      <AlarmTimelineSection alarm={alarm} />

      {/* Location (conditional) */}
      {locationParts.length > 0 && (
        <MetricRow label="Location">
          <Text size="sm">{locationParts.join(' / ')}</Text>
        </MetricRow>
      )}

      {/* Acknowledgment Info (conditional) */}
      {alarm.acknowledgedAt && (
        <>
          <Divider />
          <Stack gap="xs">
            <MetricRow label="Acknowledged At">
              <Text size="sm">{acknowledgedAtLabel}</Text>
            </MetricRow>
            <MetricRow label="Acknowledged By">
              <Text size="sm">{alarm.acknowledgedBy ?? '-'}</Text>
            </MetricRow>
          </Stack>
        </>
      )}

      {/* Actions: View Node + Acknowledge button */}
      <Divider />
      <Stack gap="xs">
        <Button
          type="button"
          variant="outline"
          size={buttonSize}
          fullWidth
          onClick={handleViewDevice}
        >
          View Device
        </Button>
        {acknowledgeSlot}
      </Stack>
    </Stack>
  )
}
