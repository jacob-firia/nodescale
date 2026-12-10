// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { Tooltip } from '@mantine/core'
import { IconExclamationCircle } from '@tabler/icons-react'

const CONTAINER_STYLE = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 2,
  backgroundColor: 'var(--ct-color-alarm-count-bg)',
  color: 'var(--mantine-color-white)',
  borderRadius: 'var(--mantine-radius-sm)',
  padding: '0 4px',
  height: 22,
  fontSize: 11,
  fontWeight: 700,
  lineHeight: 1,
} as const

const COUNT_STYLE = {
  minWidth: 16,
  textAlign: 'right' as const,
  fontVariantNumeric: 'tabular-nums',
} as const

/**
 * The rail's Alarms count: a squared red badge holding the number of alarms
 * that need attention and an alert mark, capped at 99+. A screen reader hears
 * the count with its noun, "1 alarm" or "4 alarms".
 */
export function AlarmCountBadge({ count }: { readonly count: number }) {
  return (
    <Tooltip
      label={`${count} alarm${count > 1 ? 's' : ''} requiring attention`}
    >
      <div
        style={CONTAINER_STYLE}
        aria-label={`${count} alarm${count === 1 ? '' : 's'}`}
      >
        <span style={COUNT_STYLE}>{count > 99 ? '99+' : count}</span>
        <IconExclamationCircle size={14} stroke={2.5} aria-hidden="true" />
      </div>
    </Tooltip>
  )
}
