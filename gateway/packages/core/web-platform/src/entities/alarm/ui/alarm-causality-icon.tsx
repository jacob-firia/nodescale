// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmCausalityIcon Component
 *
 * Displays an icon representing the alarm causality type.
 */

import {
  IconFlame,
  IconBolt,
  IconArrowsLeftRight,
  IconToggleRight,
  IconAlertTriangle,
  IconHelp,
} from '@tabler/icons-react'
import { getCausalityIcon, type CausalityIconName } from '../model/alarm.rules'
import type { AlarmCausality } from '../../../shared/api/generated/types.gen'

interface AlarmCausalityIconProps {
  causality: AlarmCausality | null | undefined
  size?: number
  /**
   * A theme colour name from the alarm's kind (its tier), drawn in the same
   * shade as the type pill; without it the icon keeps its causality's colour.
   */
  color?: string
}

const iconMap: Record<
  CausalityIconName,
  React.ComponentType<{ size?: number | string; style?: React.CSSProperties }>
> = {
  fire: IconFlame,
  bolt: IconBolt,
  arrows: IconArrowsLeftRight,
  toggle: IconToggleRight,
  warning: IconAlertTriangle,
  question: IconHelp,
}

const colorMap: Record<CausalityIconName, string> = {
  fire: 'var(--mantine-color-red-6)',
  bolt: 'var(--mantine-color-yellow-6)',
  arrows: 'var(--mantine-color-blue-6)',
  toggle: 'var(--mantine-color-violet-6)',
  warning: 'var(--mantine-color-red-6)',
  question: 'var(--mantine-color-dimmed)',
}

const labelMap: Record<CausalityIconName, string> = {
  fire: 'Threshold alarm',
  bolt: 'Rate of change alarm',
  arrows: 'Differential alarm',
  toggle: 'Binary alarm',
  warning: 'Sensor error',
  question: 'Unknown causality',
}

export function AlarmCausalityIcon({
  causality,
  size = 24,
  color: tierColor,
}: AlarmCausalityIconProps): React.ReactElement {
  const iconName = getCausalityIcon(causality)
  const Icon = iconMap[iconName]
  const color = tierColor
    ? `var(--mantine-color-${tierColor}-6)`
    : colorMap[iconName]

  return (
    <span role="img" aria-label={labelMap[iconName]}>
      <Icon size={size} style={{ color }} aria-hidden="true" />
    </span>
  )
}
