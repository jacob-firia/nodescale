// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Full wrapped loading state with variant-appropriate wrapper and optional header.
 * For standalone use outside of DataTable.
 */

import { Card, Box } from '@mantine/core'
import { DataTableHeader } from '../DataTableHeader'
import type { DataTableLoadingProps } from './states.types'
import { getWrapperClass } from './states.utils'
import { DataTableLoadingBody } from './DataTableLoadingBody'

export function DataTableLoading({
  className = '',
  rowCount = 5,
  columnCount = 4,
  variant = 'card',
  headerContent,
  headerPadding = 'md',
}: DataTableLoadingProps): React.ReactElement {
  const wrapperClass = getWrapperClass(variant, className)

  const content = (
    <>
      {headerContent && (
        <DataTableHeader variant={variant} padding={headerPadding}>
          {headerContent}
        </DataTableHeader>
      )}
      <DataTableLoadingBody rowCount={rowCount} columnCount={columnCount} />
    </>
  )

  if (variant === 'card') {
    return (
      <Card
        withBorder
        padding={0}
        style={{
          display: 'flex',
          flexDirection: 'column',
          flex: 1,
          minHeight: 0,
        }}
        className={wrapperClass}
      >
        {content}
      </Card>
    )
  }

  if (variant === 'panel') {
    return (
      <Card
        style={{
          display: 'flex',
          flexDirection: 'column',
          flex: 1,
          minHeight: 0,
        }}
        className={wrapperClass}
      >
        {content}
      </Card>
    )
  }

  return (
    <Box
      style={{
        display: 'flex',
        flexDirection: 'column',
        flex: 1,
        minHeight: 0,
      }}
      className={wrapperClass}
    >
      {content}
    </Box>
  )
}
