// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmTypeBadge Component
 *
 * Badge displaying alarm type with appropriate styling.
 * Follows the Color + Icon + Label pattern for accessibility.
 */

import { Badge } from '@mantine/core'
import {
  IconFlame,
  IconBattery1,
  IconWifiOff,
  IconAlertTriangle,
  IconHandStop,
  IconHelp,
  IconPlugOff,
  IconBug,
  IconApps,
} from '@tabler/icons-react'
import type { AlarmType } from '../../../shared/api/generated/types.gen'
import type { AlarmTypeIcon } from '../../../device-registry/contract'
import { registeredAlarmType } from '../../../shared/ui/alarm-type-slots'

interface AlarmTypeBadgeProps {
  /** An `AlarmType`, or a type a pack registered, which the client does not list. */
  type: AlarmType | (string & {})
  size?: 'sm' | 'md' | 'lg'
  /** A theme colour name that overrides the type's own (a kind's tier). */
  color?: string
}

interface TypeConfig {
  label: string
  color: string
  icon: AlarmTypeIcon
}

/** The framework's own types. A type here keeps this look whatever a pack says. */
const TYPE_CONFIG: Partial<Record<string, TypeConfig>> = {
  high_temperature: { label: 'High Temp', color: 'red', icon: IconFlame },
  sensor_failure: {
    label: 'Sensor Error',
    color: 'pink',
    icon: IconAlertTriangle,
  },
  safety_switch: { label: 'Safety Switch', color: 'red', icon: IconHandStop },
  low_battery: { label: 'Low Battery', color: 'yellow', icon: IconBattery1 },
  offline: { label: 'Offline', color: 'gray', icon: IconWifiOff },
  sensor_offline: {
    label: 'Sensor Offline',
    color: 'orange',
    icon: IconPlugOff,
  },
  bus_fault: { label: 'Bus Fault', color: 'red', icon: IconAlertTriangle },
  app_failure: { label: 'App Failure', color: 'grape', icon: IconBug },
  // An alarm bit an app's spec declares; its message is the bit's own label.
  app_alarm: { label: 'App Alarm', color: 'indigo', icon: IconApps },
}

/** A type a pack describes (`WebPack.alarmTypes`). */
function packConfig(type: string): TypeConfig | undefined {
  const presentation = registeredAlarmType(type)
  if (!presentation) return undefined
  return {
    label: presentation.label,
    color: presentation.color,
    icon: presentation.icon ?? IconHelp,
  }
}

/**
 * A type neither this table nor a pack describes (`door_ajar`, say).
 * Its label is the type's own words, `Door Ajar`.
 */
function fallbackConfig(type: string): TypeConfig {
  const words = type
    .split('_')
    .filter(Boolean)
    .map(w => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
  return { label: words || 'Unknown', color: 'gray', icon: IconHelp }
}

export function AlarmTypeBadge({
  type,
  size = 'md',
  color,
}: AlarmTypeBadgeProps): React.ReactElement {
  const config = TYPE_CONFIG[type] ?? packConfig(type) ?? fallbackConfig(type)
  const badgeSize = size === 'lg' ? 'lg' : size === 'sm' ? 'sm' : 'md'
  const iconSize = badgeSize === 'lg' ? 16 : badgeSize === 'sm' ? 12 : 14
  const Icon = config.icon

  return (
    <Badge
      color={color ?? config.color}
      size={badgeSize}
      leftSection={<Icon size={iconSize} aria-hidden="true" />}
      role="status"
      aria-label={`Alarm type: ${config.label}`}
    >
      {config.label}
    </Badge>
  )
}
