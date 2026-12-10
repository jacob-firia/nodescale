// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AlarmAcknowledgeButton Component
 *
 * Smart acknowledge button with three states:
 * - "Acknowledge" (primary, enabled)
 * - "Awaiting RTN" (warning outline, disabled)
 * - "Acknowledged" (success outline, disabled)
 *
 * A role the gateway would refuse sees "Acknowledge" disabled, with the reason on
 * screen under it (never in a tooltip alone, which a phone cannot reach).
 */

import { useId } from 'react'
import { Button } from '@mantine/core'
import { IconCheck, IconClock } from '@tabler/icons-react'
import { getAcknowledgeButtonState } from '../../../entities/alarm/model/alarm.rules'
import { useAlarmActionSize } from '../../../entities/alarm/ui/alarm-detail-content'
import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import { useCan } from '../../../shared/hooks/use-can'
import { minimumRole } from '../../../shared/lib/roles'
import { DisabledReasonView } from '../../../shared/ui/disabled-reason'

const ACKNOWLEDGE = 'POST /api/v1/alarms/{alarm_id}/acknowledge'

interface AlarmAcknowledgeButtonProps {
  alarm: Alarm
  onAcknowledge: () => void
  isPending?: boolean
}

export function AlarmAcknowledgeButton({
  alarm,
  onAcknowledge,
  isPending = false,
}: AlarmAcknowledgeButtonProps): React.ReactElement {
  const state = getAcknowledgeButtonState(alarm)
  const canAcknowledge = useCan(ACKNOWLEDGE)
  const reasonId = useId()
  const size = useAlarmActionSize()

  if (state === 'acknowledged') {
    return (
      <Button
        variant="outline"
        color="green"
        size={size}
        fullWidth
        disabled
        leftSection={<IconCheck size={20} aria-hidden="true" />}
        title="This alarm has already been acknowledged"
      >
        Acknowledged
      </Button>
    )
  }

  if (state === 'awaiting-rtn') {
    return (
      <Button
        variant="outline"
        color="yellow"
        size={size}
        fullWidth
        disabled
        leftSection={<IconClock size={20} aria-hidden="true" />}
        title="Alarm is still active — acknowledgment available after return to normal"
      >
        Awaiting RTN
      </Button>
    )
  }

  return (
    <>
      <Button
        variant="filled"
        size={size}
        fullWidth
        onClick={onAcknowledge}
        disabled={isPending || !canAcknowledge}
        loading={isPending}
        aria-busy={isPending}
        {...(!canAcknowledge && { 'aria-describedby': reasonId })}
      >
        Acknowledge
      </Button>
      {!canAcknowledge && (
        <DisabledReasonView
          need={minimumRole(ACKNOWLEDGE)}
          subject="this"
          id={reasonId}
        />
      )}
    </>
  )
}
