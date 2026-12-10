// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { forwardRef } from 'react'
import { Box, type MantineSpacing } from '@mantine/core'
import classes from './DataTableHeader.module.css'

interface DataTableHeaderProps {
  children: React.ReactNode
  variant: 'card' | 'panel' | 'plain'
  padding?: MantineSpacing
  hideBorder?: boolean
  floatingHeader?: boolean
}

/**
 * DataTableHeader Component
 *
 * Renders the header section of a DataTable with variant-specific styling.
 * Used for embedding toolbars and filters inside the table card/panel.
 *
 * @example
 * <DataTableHeader variant="panel" padding="md">
 *   <Group><TextInput /><Button /></Group>
 * </DataTableHeader>
 */
export const DataTableHeader = forwardRef<HTMLDivElement, DataTableHeaderProps>(
  function DataTableHeader(
    {
      children,
      // variant is used by parent DataTable for conditional rendering decisions
      variant: _variant,
      padding = 'md',
      hideBorder = false,
      floatingHeader = false,
    },
    ref,
  ) {
    return (
      <Box
        ref={ref}
        {...(floatingHeader && classes['floating'] && { className: classes['floating'] })}
        style={{
          ...(!hideBorder && { borderBottom: `1px solid var(--mantine-color-default-border)` }),
          ...(!floatingHeader && { flexShrink: 0 }),
        }}
        p={padding}
      >
        {children}
      </Box>
    )
  },
)
