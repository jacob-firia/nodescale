// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export type AlarmState = 'active' | 'acknowledged' | 'rtn'

export interface AlarmStateInput {
  readonly active: boolean
  readonly acknowledged: boolean
}

/**
 * Resolve an alarm's display state from its raw active/acknowledged fields.
 *
 * Precedence table:
 *   active=true,  acknowledged=false → 'active'       (needs attention)
 *   active=true,  acknowledged=true  → 'acknowledged' (seen, still firing)
 *   active=false                     → 'rtn'          (returned to normal)
 *
 * RTN takes precedence over acknowledged when active=false.
 * The one copy of this rule; the alarm surfaces all call it.
 */
export function resolveAlarmState(input: AlarmStateInput): AlarmState {
  if (input.active && !input.acknowledged) return 'active'
  if (input.active && input.acknowledged) return 'acknowledged'
  return 'rtn'
}
