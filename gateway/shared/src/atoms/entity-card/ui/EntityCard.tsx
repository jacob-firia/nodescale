// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { CSSProperties } from 'react'
import type { MantineColor } from '@mantine/core'
import { clsx } from 'clsx'
import { BaseCard } from '../../base-card'
import interactiveStyles from '../../../shared/styles/interactive.module.css'
import classes from './EntityCard.module.css'

export interface EntityCardProps {
  children: React.ReactNode
  /** Dynamic border color based on entity status */
  statusColor?: MantineColor
  /** Visual selection indicator (blue outline) */
  selected?: boolean
  /** Click handler — makes card interactive with hover state */
  onClick?: React.MouseEventHandler<HTMLDivElement>
  /** Smaller padding for compact grids */
  compact?: boolean
  /** Custom className */
  className?: string
  /** Inline styles forwarded to the card root */
  style?: CSSProperties
}

export function EntityCard({
  children,
  statusColor,
  selected,
  onClick,
  compact,
  className,
  style,
}: EntityCardProps): React.ReactElement {
  const baseProps = {
    p: compact ? ('xs' as const) : ('md' as const),
    className: clsx(
      onClick && interactiveStyles['interactiveCard'],
      onClick && classes['clickable'],
      selected && classes['selected'],
      className
    ),
    style: {
      ...(statusColor && {
        borderColor: `var(--mantine-color-${statusColor}-5)`,
      }),
      ...style,
    },
  }

  return onClick ? (
    <BaseCard {...baseProps} onClick={onClick}>
      {children}
    </BaseCard>
  ) : (
    <BaseCard {...baseProps}>{children}</BaseCard>
  )
}
