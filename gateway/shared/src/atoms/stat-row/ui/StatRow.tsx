// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineColor } from '@mantine/core'
import { Text } from '@mantine/core'
import type { ReactNode } from 'react'
import { clsx } from 'clsx'
import classes from './StatRow.module.css'

export interface StatRowItem {
  label: string
  value: ReactNode
  color?: MantineColor
  emphasis?: boolean
}

export interface StatRowProps {
  items: StatRowItem[]
  /**
   * 'around' spreads stats across the full row (KPI-tile feel); 'start' and
   * 'center' cluster them with fixed gaps so they read as one group on wide
   * cards — left-pinned or centered respectively. Default 'around'.
   */
  justify?: 'around' | 'start' | 'center'
}

export function StatRow({
  items,
  justify = 'around',
}: StatRowProps): React.ReactElement {
  return (
    <div
      className={clsx(
        classes['root'],
        justify === 'start' && classes['justifyStart'],
        justify === 'center' && classes['justifyCenter']
      )}
    >
      {items.length > 0 &&
        items.map(item => (
          <div key={item.label} className={classes['item']}>
            <Text
              size="xs"
              c="dimmed"
              tt="uppercase"
              style={{ letterSpacing: '0.05em' }}
            >
              {item.label}
            </Text>
            {/* component="div": values are arbitrary ReactNodes (icon+text
                Groups render a div), which is invalid inside Text's default
                <p>. */}
            <Text
              component="div"
              size={item.emphasis ? 'lg' : 'sm'}
              fw={item.emphasis ? 700 : 500}
              {...(item.color && { c: item.color })}
            >
              {item.value}
            </Text>
          </div>
        ))}
    </div>
  )
}
