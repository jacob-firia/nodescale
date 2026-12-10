// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { MantineSpacing } from '@mantine/core'

export type Variant = 'card' | 'panel' | 'plain'

export interface DataTableLoadingBodyProps {
  rowCount?: number
  columnCount?: number
}

export interface DataTableErrorBodyProps {
  error: Error
  variant?: Variant | undefined
  title?: string | undefined
  onRetry?: (() => void) | undefined
}

export interface DataTableEmptyBodyProps {
  message?: React.ReactNode | undefined
  variant?: Variant | undefined
  onRetry?: (() => void) | undefined
  actionLabel?: string | undefined
  onAction?: (() => void) | undefined
  type?: 'no-data' | 'no-results' | undefined
  title?: string | undefined
}

export interface DataTableLoadingProps extends DataTableLoadingBodyProps {
  className?: string
  variant?: Variant
  headerContent?: React.ReactNode
  headerPadding?: MantineSpacing
}

export interface DataTableErrorProps extends DataTableErrorBodyProps {
  className?: string
  headerContent?: React.ReactNode
  headerPadding?: MantineSpacing
}

export interface DataTableEmptyProps extends DataTableEmptyBodyProps {
  className?: string
  headerContent?: React.ReactNode
  headerPadding?: MantineSpacing
}
