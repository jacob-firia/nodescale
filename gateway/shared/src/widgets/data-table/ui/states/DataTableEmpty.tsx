// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Full wrapped empty state with variant-appropriate wrapper and optional header.
 * For standalone use outside of DataTable.
 */

import { Card, Box } from '@mantine/core'
import { DataTableHeader } from '../DataTableHeader'
import type { DataTableEmptyProps } from './states.types'
import { getWrapperClass } from './states.utils'
import { DataTableEmptyBody } from './DataTableEmptyBody'

export function DataTableEmpty({
  message,
  className = '',
  variant = 'card',
  onRetry,
  actionLabel,
  onAction,
  headerContent,
  headerPadding = 'md',
  type = 'no-data',
  title,
}: DataTableEmptyProps): React.ReactElement {
  const wrapperClass = getWrapperClass(variant, className)

  const content = (
    <>
      {headerContent && (
        <DataTableHeader variant={variant} padding={headerPadding}>
          {headerContent}
        </DataTableHeader>
      )}
      <DataTableEmptyBody
        message={message}
        variant={variant}
        onRetry={onRetry}
        actionLabel={actionLabel}
        onAction={onAction}
        type={type}
        title={title}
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
