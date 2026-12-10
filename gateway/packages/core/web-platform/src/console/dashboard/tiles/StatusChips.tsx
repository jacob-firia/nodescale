// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement } from 'react'
import { Text } from '@mantine/core'
import classes from './StatusChips.module.css'
import type { ServiceStatusVm } from './network-status.vm'

/**
 * The gateway's links (cloud, VPN, each radio) as small chips: a dot coloured
 * by tone, the link's name and its state. Each chip is a list item named
 * "<link>: <state>", so a screen reader reads the pair together.
 */
export function StatusChips({
  items,
}: {
  readonly items: readonly ServiceStatusVm[]
}): ReactElement | null {
  if (items.length === 0) return null
  return (
    <ul className={classes['list']} aria-label="Connections">
      {items.map(item => (
        <li
          key={item.label}
          className={classes['chip']}
          aria-label={`${item.label}: ${item.statusLabel}`}
        >
          <i
            className={classes['dot']}
            data-tone={item.tone}
            aria-hidden="true"
          />
          {item.label}
          <Text span size="xs" c="dimmed">
            {item.statusLabel}
          </Text>
        </li>
      ))}
    </ul>
  )
}
