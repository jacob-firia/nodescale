// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Icon } from '@tabler/icons-react'
import { Group, Text, Title, useMantineTheme } from '@mantine/core'
import { IconArrowNarrowRight } from '@tabler/icons-react'
import { Link } from 'react-router-dom'
import { clsx } from 'clsx'
import { BaseCard, type BaseCardProps } from '../../base-card'
import interactiveStyles from '../../../shared/styles/interactive.module.css'
import classes from './InfoCard.module.css'
import { SkeletonRegion, SkeletonText } from '@iot/ui/skeletons'

const SUBTITLE_OFFSET = 2

export interface InfoCardProps {
  children?: React.ReactNode
  title?: string
  subtitle?: string
  icon?: Icon
  /**
   * Draw the header icon in the theme's primary colour at full strength,
   * rather than faded in the text colour: for a page of cards whose icons
   * mark each card's subject at a glance (a dashboard), where a faded icon
   * reads as disabled.
   */
  iconAccent?: boolean
  /**
   * The title's heading level, 4 by default. A card that stands among a
   * page's top-level cards (a settings section drawing its own cards) takes
   * their level, so the page's headings do not skip one.
   */
  titleOrder?: 2 | 3 | 4 | 5 | 6
  actions?: React.ReactNode
  footer?: React.ReactNode
  loading?: boolean
  className?: string
  /** Polymorphic component override, passed to BaseCard (e.g., 'section') */
  component?: React.ElementType
  /** Padding override, passed to BaseCard. Ignored when `bodyFlush` is set. */
  p?: BaseCardProps['p']
  /**
   * Body runs edge to edge, for content that owns its own frame: a map, a
   * chart canvas, a full-bleed table or image. The header and footer keep
   * their padding and the header gains a rule, so the media reads as the
   * card's contents rather than as something overlapping it.
   *
   * A plain padding override cannot do this. `p` goes to the card root, so
   * setting it to zero strips the header's padding along with the body's.
   */
  bodyFlush?: boolean
  /** When provided, the entire card becomes a clickable link with an arrow indicator */
  to?: string
}

export function InfoCard({
  children,
  title,
  subtitle,
  icon: IconComponent,
  iconAccent,
  titleOrder = 4,
  actions,
  footer,
  loading,
  className,
  component,
  p,
  bodyFlush,
  to,
}: InfoCardProps): React.ReactElement {
  const theme = useMantineTheme()
  // A card titled at section level (order 3 or above) sits among the
  // settings cards, so it takes their heading: a 22 px icon and the medium
  // gap before its content. A smaller title keeps the compact heading.
  const sectionLevel = titleOrder <= 3
  const showHeader = !!(title || actions || to)
  const fullClass = clsx(
    to && interactiveStyles['interactiveCard'],
    to && classes['linkable'],
    className
  )

  const card = (
    <BaseCard
      className={fullClass}
      component={component}
      {...(bodyFlush ? { p: 0 as const } : p !== undefined ? { p } : {})}
    >
      {showHeader && (
        <Group
          justify="space-between"
          align="flex-start"
          gap="xs"
          mb={bodyFlush ? 0 : sectionLevel ? 'md' : 'sm'}
          {...(bodyFlush ? { className: classes['flushHeader'] } : {})}
        >
          <div>
            {title && (
              <Group gap="xs" align="center" wrap="nowrap">
                {IconComponent && (
                  <IconComponent
                    size={sectionLevel ? 22 : 20}
                    style={
                      iconAccent
                        ? {
                            color: `var(--mantine-color-${theme.primaryColor}-text)`,
                            flexShrink: 0,
                          }
                        : { opacity: 0.6, flexShrink: 0 }
                    }
                    aria-hidden="true"
                  />
                )}
                <Title order={titleOrder}>{title}</Title>
              </Group>
            )}
            {subtitle && (
              <Text size="sm" c="dimmed" mt={SUBTITLE_OFFSET}>
                {subtitle}
              </Text>
            )}
          </div>
          {(actions || to) && (
            <Group gap="xs">
              {actions}
              {to && (
                <IconArrowNarrowRight
                  size={20}
                  className={classes['linkIcon']}
                  aria-hidden="true"
                />
              )}
            </Group>
          )}
        </Group>
      )}
      <div className={classes['content']}>
        {loading ? (
          <SkeletonRegion>
            <SkeletonText lines={3} />
          </SkeletonRegion>
        ) : (
          children
        )}
      </div>
      {footer !== undefined && bodyFlush ? (
        <div className={classes['flushFooter']}>{footer}</div>
      ) : (
        footer
      )}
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
