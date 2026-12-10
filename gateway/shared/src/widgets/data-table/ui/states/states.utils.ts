// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Variant } from './states.types'

export function getWrapperClass(variant: Variant, className: string): string {
  switch (variant) {
    case 'card':
    case 'panel':
      return className
    default:
      return className
  }
}

/** Get skeleton width based on column index for visual variety */
export function getSkeletonWidth(colIndex: number, isHeader: boolean): string {
  if (isHeader) {
    const headerWidths = ['60%', '70%', '50%', '65%', '55%']
    return headerWidths[colIndex % headerWidths.length] ?? '60%'
  }
  const bodyWidths = ['75%', '90%', '60%', '85%', '70%']
  return bodyWidths[colIndex % bodyWidths.length] ?? '75%'
}
