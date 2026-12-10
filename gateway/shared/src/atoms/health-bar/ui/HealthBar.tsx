// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Icon } from '@tabler/icons-react'
import type { MantineColor } from '@mantine/core'
import { Progress, Text } from '@mantine/core'
import { BulletBar, type BulletZone } from '../../bullet-bar'
import classes from './HealthBar.module.css'

export interface HealthBarItem {
  /** Short uppercase label (e.g. "CPU", "Memory"). */
  label: string
  /** 0–100 metric value. `null` renders an empty/no-data treatment. */
  value: number | null
  /** Mantine color token for the value-text and (when zones omitted) the Progress fill. */
  color: MantineColor
  /** Optional Tabler icon prepended to the label. */
  icon?: Icon
  /**
   * Optional bullet-graph threshold zones. When supplied, the row renders
   * a `<BulletBar>` with banded background + tick marks instead of a plain
   * Mantine `<Progress>`. Recommended for any metric where the thresholds
   * carry information (CPU/Mem/Disk, battery state-of-charge).
   */
  zones?: ReadonlyArray<BulletZone>
}

export interface HealthBarProps {
  items: HealthBarItem[]
}

const NO_DATA_DASH = '—'
const LABEL_LETTER_SPACING_STYLE = { letterSpacing: '0.05em' } as const
const VALUE_TEXT_STYLE = {
  fontVariantNumeric: 'tabular-nums',
  minWidth: '3.5ch',
} as const

function formatValue(value: number | null): string {
  if (value === null) return NO_DATA_DASH
  return Number.isInteger(value) ? `${value}%` : `${value.toFixed(1)}%`
}

export function HealthBar({ items }: HealthBarProps): React.ReactElement {
  return (
    <div className={classes['root']}>
      {items.length > 0 &&
        items.map(({ label, value, color, icon: IconComponent, zones }) => {
          const valueLabel = formatValue(value)
          const ariaLabel = `${label} usage: ${valueLabel}`
          return (
            <div key={label} className={classes['row']}>
              <div className={classes['labelGroup']}>
                {IconComponent && (
                  <IconComponent size={12} aria-hidden="true" />
                )}
                <Text
                  size="xs"
                  c="dimmed"
                  tt="uppercase"
                  style={LABEL_LETTER_SPACING_STYLE}
                >
                  {label}
                </Text>
              </div>
              <div className={classes['valueText']}>
                <Text
                  size="xs"
                  fw={700}
                  ta="right"
                  c={value === null ? 'dimmed' : color}
                  style={VALUE_TEXT_STYLE}
                >
                  {valueLabel}
                </Text>
              </div>
              <div className={classes['barSlot']}>
                {zones ? (
                  <BulletBar
                    value={value}
                    zones={zones}
                    ariaLabel={ariaLabel}
                  />
                ) : (
                  <Progress
                    value={value ?? 0}
                    color={color}
                    size="sm"
                    radius="xl"
                    aria-label={ariaLabel}
                  />
                )}
              </div>
            </div>
          )
        })}
    </div>
  )
}
