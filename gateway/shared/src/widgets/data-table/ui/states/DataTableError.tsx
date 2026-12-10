// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Full wrapped error state with variant-appropriate wrapper and optional header.
 * For standalone use outside of DataTable.
 */

import { Card, Box } from '@mantine/core'
import { DataTableHeader } from '../DataTableHeader'
import type { DataTableErrorProps } from './states.types'
import { getWrapperClass } from './states.utils'
import { DataTableErrorBody } from './DataTableErrorBody'

export function DataTableError({
  error,
  className = '',
  variant = 'card',
  headerContent,
  headerPadding = 'md',
  title = 'Failed to load data',
  onRetry,
}: DataTableErrorProps): React.ReactElement {
  const wrapperClass = getWrapperClass(variant, className)

  const content = (
    <>
      {headerContent && (
        <DataTableHeader variant={variant} padding={headerPadding}>
          {headerContent}
        </DataTableHeader>
      )}
      <DataTableErrorBody
        error={error}
        variant={variant}
        title={title}
        onRetry={onRetry}
      />
    </>
  )

  if (variant === 'card') {
    return (
      <Card
        withBorder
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
