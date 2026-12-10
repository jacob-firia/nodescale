// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmStateBadge Component
 *
 * Badge displaying alarm state (active/acknowledged/rtn).
 * Follows the Color + Icon + Label pattern for accessibility.
 *
 * State derivation via resolveAlarmState:
 * - active=true,  ack=false → 'active'       (red)    needs attention
 * - active=true,  ack=true  → 'acknowledged' (cyan)   seen, still firing
 * - active=false            → 'rtn'          (yellow) returned to normal
 */

import { Badge } from '@mantine/core'
import {
  IconAlertCircle,
  IconCheck,
  IconArrowBackUp,
} from '@tabler/icons-react'
import { resolveAlarmState } from '../lib/resolve-alarm-state'

interface AlarmStateBadgeProps {
  active: boolean
  acknowledged: boolean
  size?: 'sm' | 'md' | 'lg'
}

export function AlarmStateBadge({
  active,
  acknowledged,
  size = 'md',
}: AlarmStateBadgeProps): React.ReactElement {
  const badgeSize = size === 'lg' ? 'lg' : size === 'sm' ? 'sm' : 'md'
  const iconSize = badgeSize === 'lg' ? 16 : badgeSize === 'sm' ? 12 : 14
  const state = resolveAlarmState({ active, acknowledged })

  if (state === 'acknowledged') {
    return (
      <Badge
        color="cyan"
        size={badgeSize}
        leftSection={<IconCheck size={iconSize} aria-hidden="true" />}
        role="status"
        aria-label="Alarm acknowledged"
      >
        Acknowledged
      </Badge>
    )
  }

  if (state === 'rtn') {
    return (
      <Badge
        color="yellow"
        size={badgeSize}
        leftSection={<IconArrowBackUp size={iconSize} aria-hidden="true" />}
        role="status"
        aria-label="Alarm returned to normal - awaiting acknowledgment"
      >
        RTN
      </Badge>
    )
  }

  return (
    <Badge
      color="red"
      size={badgeSize}
      leftSection={<IconAlertCircle size={iconSize} aria-hidden="true" />}
      role="status"
      aria-label="Active alarm - requires attention"
    >
      Active
    </Badge>
  )
}
