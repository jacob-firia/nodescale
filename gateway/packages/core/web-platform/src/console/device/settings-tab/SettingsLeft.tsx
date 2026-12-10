// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Settings tab's "N left": how many checklist items the node still needs
 * before it is set up. Nothing while none are left.
 */
import type { ReactElement } from 'react'
import { Badge } from '@mantine/core'

import { setupSummary } from '../setup-status'
import { useChecklist } from './settings-tab.queries'
import classes from './settings-tab.module.css'

export function SettingsLeft({
  deviceId,
}: {
  readonly deviceId: string
}): ReactElement | null {
  const left = useSettingsLeft(deviceId)
  if (left === 0) return null
  return (
    <Badge
      size="xs"
      radius="sm"
      className={classes.tabLeft}
      aria-label={`${left} left to set up`}
    >
      {left} left
    </Badge>
  )
}

/** How many checklist items the node still needs; 0 until the checklist loads. */
export function useSettingsLeft(deviceId: string): number {
  const checklist = useChecklist(deviceId)
  return checklist.data ? setupSummary(checklist.data.items).left.length : 0
}
