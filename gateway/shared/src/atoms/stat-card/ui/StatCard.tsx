// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Icon } from '@tabler/icons-react'
import type { MantineColor, ThemeIconVariant } from '@mantine/core'
import { Text, ThemeIcon } from '@mantine/core'
import clsx from 'clsx'
import { Link } from 'react-router-dom'
import { BaseCard } from '../../base-card'
import interactiveStyles from '../../../shared/styles/interactive.module.css'
import classes from './StatCard.module.css'
import { SkeletonRegion, SkeletonStat } from '@iot/ui/skeletons'

export interface StatCardProps {
  /** Big metric value (number, string, or ReactNode) */
  value: React.ReactNode
  /** Label below the value */
  label: string
  /** Optional icon above the value */
  icon?: Icon
  /** ThemeIcon background color. Omitted ⇒ the app's brand primary (the
   * adaptive ThemeIcon falls back to `theme.primaryColor`), so each product's
   * StatCards carry their own brand out of the box. */
  iconColor?: MantineColor
  /** ThemeIcon variant. Omitted ⇒ the theme's default (a solid tile); `light`
   * gives a quiet tinted tile, for a value that reports nothing to act on. */
  iconVariant?: ThemeIconVariant
  /** Color for the hero value text */
  valueColor?: MantineColor
  /**
   * Optional description below the label. Usually a string; an app may pass a
   * link here, but not together with `to`, which already makes the whole card
   * a link (a link inside a link).
   */
  description?: React.ReactNode
  /** Custom className */
  className?: string
  /** When provided, the entire card becomes a clickable link */
  to?: string
  /** When true, renders a skeleton placeholder */
  loading?: boolean
}

export function StatCard({
  value,
  label,
  icon: IconComponent,
  iconColor,
  iconVariant,
  valueColor,
  description,
  className,
  to,
  loading = false,
}: StatCardProps): React.ReactElement {
  if (loading) {
    return (
      <BaseCard {...(className ? { className } : {})}>
        <div className={classes['content']}>
          <SkeletonRegion>
            <SkeletonStat />
          </SkeletonRegion>
        </div>
      </BaseCard>
    )
  }

  const card = (
    <BaseCard
      className={clsx(
        to && interactiveStyles['interactiveCard'],
        to && classes['linkable'],
        className
      )}
    >
      <div className={classes['content']}>
        {IconComponent && (
          <ThemeIcon
            size="lg"
            {...(iconColor ? { color: iconColor } : {})}
            {...(iconVariant ? { variant: iconVariant } : {})}
          >
            <IconComponent size={20} />
          </ThemeIcon>
        )}
        <Text size="xl" fw={700} lh={1} {...(valueColor && { c: valueColor })}>
          {value}
        </Text>
        <Text size="sm" c="dimmed">
          {label}
        </Text>
        {description && (
          <Text size="xs" c="dimmed">
            {description}
          </Text>
        )}
      </div>
    </BaseCard>
  )

  if (to) {
    return (
      <Link to={to} className={classes['link']}>
        {card}
      </Link>
    )
  }

  return card
}
