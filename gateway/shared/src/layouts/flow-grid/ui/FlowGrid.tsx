// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSize } from '@mantine/core'
import classes from './FlowGrid.module.css'

const MANTINE_SPACING: Record<string, string> = {
  xs: 'var(--mantine-spacing-xs)',
  sm: 'var(--mantine-spacing-sm)',
  md: 'var(--mantine-spacing-md)',
  lg: 'var(--mantine-spacing-lg)',
  xl: 'var(--mantine-spacing-xl)',
}

export interface FlowGridProps extends React.HTMLAttributes<HTMLDivElement> {
  minItemWidth?: number
  gap?: MantineSize | number
}

export function FlowGrid({
  minItemWidth = 100,
  gap = 'xs',
  style,
  children,
  ...rest
}: FlowGridProps): React.ReactElement {
  const gapValue = typeof gap === 'number' ? `${gap}px` : (MANTINE_SPACING[gap] ?? gap)

  return (
    <div
      className={classes['root']}
      style={{
        '--flow-min': `${minItemWidth}px`,
        '--flow-gap': gapValue,
        ...style,
      } as React.CSSProperties}
      {...rest}
    >
      {children}
    </div>
  )
}
