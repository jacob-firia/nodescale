// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The rail's Alarms count: the gateway's count of
 * alarms that need someone now (`annunciated`, which leaves out an alarm that
 * has recovered, so the badge goes back to nothing on its own), in the shared
 * squared red badge. Nothing is drawn while the count loads or is zero.
 */
import type { ReactElement } from 'react'
import { useAlarmCounts } from '../../entities/alarm'
import { AlarmCountBadge } from '../../shared/ui/alarm-count-badge'

export function AlarmsNavBadge(): ReactElement | null {
  const { data } = useAlarmCounts()
  const count = data?.annunciated ?? 0
  return count > 0 ? <AlarmCountBadge count={count} /> : null
}
