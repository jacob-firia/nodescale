// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { CardProps } from '@mantine/core'
import { Card } from '@mantine/core'
import { clsx } from 'clsx'
import { useContext } from 'react'
import { CardPaddingContext } from './card-padding'
import classes from './BaseCard.module.css'

export interface BaseCardProps
  extends
    Omit<CardProps, 'withBorder'>,
    Pick<
      React.HTMLAttributes<HTMLElement>,
      | 'role'
      | 'tabIndex'
      | 'onKeyDown'
      | 'onKeyUp'
      | 'onFocus'
      | 'onBlur'
      | 'aria-label'
      | 'aria-labelledby'
      | 'aria-describedby'
      | 'aria-expanded'
      | 'aria-haspopup'
      | 'aria-selected'
      | 'aria-disabled'
      | 'aria-controls'
    > {
  children: React.ReactNode
  /** Optional click handler forwarded to the card root element */
  onClick?: React.MouseEventHandler<HTMLDivElement>
  /** Polymorphic component prop — renders the card root as a different element (e.g. "section", "article") */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  component?: any
}

export function BaseCard({
  children,
  className,
  p,
  ...rest
}: BaseCardProps): React.ReactElement {
  const layoutPadding = useContext(CardPaddingContext)
  return (
    <Card
      withBorder
      p={p ?? layoutPadding ?? 'md'}
      className={clsx(classes['root'], className)}
      {...rest}
    >
      <CardPaddingContext.Provider value={undefined}>
        {children}
      </CardPaddingContext.Provider>
    </Card>
  )
}
