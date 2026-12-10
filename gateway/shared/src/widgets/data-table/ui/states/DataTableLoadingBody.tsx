// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Loading skeleton body without any wrapper.
 * Used inside DataTable to keep the header mounted during loading transitions.
 */

import { Skeleton, Box } from '@mantine/core'
import type { DataTableLoadingBodyProps } from './states.types'
import { getSkeletonWidth } from './states.utils'

export function DataTableLoadingBody({
  rowCount = 5,
  columnCount = 4,
}: DataTableLoadingBodyProps): React.ReactElement {
  return (
    <Box style={{ flex: 1, minHeight: 0 }} data-testid="data-table-loading">
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              {Array.from({ length: columnCount }).map((_, i) => (
                <th key={i} scope="col" style={{ padding: 'var(--mantine-spacing-sm) var(--mantine-spacing-md)' }}>
                  <Skeleton
                    height={14}
                    width={getSkeletonWidth(i, true)}
                    style={{ opacity: 0.7 }}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: rowCount }).map((_, rowIndex) => (
              <tr key={rowIndex}>
                {Array.from({ length: columnCount }).map((_, colIndex) => (
                  <td key={colIndex} style={{ padding: 'var(--mantine-spacing-sm) var(--mantine-spacing-md)' }}>
                    <Skeleton
                      height={16}
                      width={getSkeletonWidth((rowIndex + colIndex) % 5, false)}
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Box>
  )
}
